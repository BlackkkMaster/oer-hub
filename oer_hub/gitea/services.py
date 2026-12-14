import hashlib
import hmac
import os
from pathlib import Path
from typing import Optional

from catalog.models import Course, Material, MaterialVersion, Release
from django.utils.dateparse import parse_datetime
from django.utils.timezone import now

from gitea.client import GiteaClient


def get_gitea_client() -> GiteaClient:
    return GiteaClient()


def get_org_name() -> str:
    return os.getenv("GITEA_ORG_NAME", "department-oer")


def get_external_base_url() -> str:
    return os.getenv("GITEA_EXTERNAL_URL", "http://localhost:3000").rstrip("/")


def get_webhook_secret() -> str:
    return os.getenv("GITEA_WEBHOOK_SECRET", "")


def verify_webhook_signature(
    body: bytes, signature: str, secret: Optional[str] = None
) -> bool:
    key = get_webhook_secret() if secret is None else secret
    if not key:
        return True
    if not signature:
        return False
    expected = hmac.new(key.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def sync_user_account(user, password: Optional[str] = None):
    client = get_gitea_client()
    git_username = user.username.lower().replace("@", "_").replace(".", "_")
    user_pass = password or os.getenv(
        "GITEA_DEFAULT_USER_PASSWORD", "OerUserSecret2026!"
    )
    client.ensure_user(username=git_username, email=user.email, password=user_pass)

    profile = getattr(user, "profile", None)
    if profile:
        max_repos = -1 if (profile.is_teacher or profile.is_admin) else 0
        try:
            client.update_user(
                username=git_username,
                login_name=git_username,
                max_repo_creation=max_repos,
            )
        except Exception:
            pass
        if not profile.git_username:
            profile.git_username = git_username
            profile.save(update_fields=["git_username"])
    return git_username


def grant_course_access(course, user, permission: str = "write"):
    profile = getattr(user, "profile", None)
    git_username = getattr(profile, "git_username", "") if profile else ""
    if not git_username:
        return None
    client = get_gitea_client()
    return client.add_repo_collaborator(
        owner=get_org_name(),
        repo=course.slug,
        username=git_username,
        permission=permission,
    )


def sync_course_repository(course):
    client = get_gitea_client()
    org_name = get_org_name()
    repo_data = client.ensure_org_repo(
        org=org_name,
        name=course.slug,
        description=course.description or course.name,
    )

    external_base = get_external_base_url()
    clone_url = f"{external_base}/{org_name}/{course.slug}.git"
    html_url = f"{external_base}/{org_name}/{course.slug}"

    course.git_repository_url = html_url
    course.git_clone_url = clone_url
    course.save(update_fields=["git_repository_url", "git_clone_url"])

    try:
        grant_course_access(course, course.teacher, permission="write")
    except Exception:
        pass
    return repo_data


def _extract_repo_slug(payload: dict) -> str:
    repo = payload.get("repository") or {}
    return repo.get("name") or ""


def _build_archive_url(course: Course, tag_name: str) -> str:
    if course.git_repository_url:
        base = course.git_repository_url.rstrip("/")
    else:
        base = f"{get_external_base_url()}/{get_org_name()}/{course.slug}"
    return f"{base}/archive/{tag_name}.zip"


def process_release_event(payload: dict) -> Optional[Release]:
    slug = _extract_repo_slug(payload)
    release_data = payload.get("release") or {}
    tag_name = release_data.get("tag_name")
    if not slug or not tag_name:
        return None

    course = Course.objects.filter(slug=slug).first()
    if not course:
        return None

    action = payload.get("action", "")
    if action == "deleted":
        Release.objects.filter(course=course, tag_name=tag_name).delete()
        return None

    published_at = parse_datetime(release_data.get("published_at") or "")
    release, _ = Release.objects.update_or_create(
        course=course,
        tag_name=tag_name,
        defaults={
            "title": release_data.get("name") or tag_name,
            "notes": release_data.get("body") or "",
            "archive_url": release_data.get("zipball_url")
            or _build_archive_url(course, tag_name),
            "is_prerelease": bool(release_data.get("prerelease", False)),
            "published_at": published_at or now(),
        },
    )
    return release


def _next_material_version(material: Material) -> str:
    count = material.versions.count() + 1
    candidate = f"v{count}.0"
    while material.versions.filter(version=candidate).exists():
        count += 1
        candidate = f"v{count}.0"
    return candidate


def process_push_event(payload: dict) -> int:
    slug = _extract_repo_slug(payload)
    if not slug:
        return 0
    course = Course.objects.filter(slug=slug).first()
    if not course:
        return 0

    commits = payload.get("commits") or []
    created_count = 0
    for commit in commits:
        commit_message = (commit.get("message") or "").strip().splitlines()
        summary = commit_message[0] if commit_message else "Обновление в Git"
        commit_sha = (commit.get("id") or "")[:12]
        changed_paths = list(commit.get("added") or []) + list(
            commit.get("modified") or []
        )
        for file_path in dict.fromkeys(changed_paths):
            material, created = Material.objects.get_or_create(
                course=course,
                file_path=file_path,
                defaults={
                    "title": Path(file_path).name,
                    "description": summary,
                    "release_version": "v1.0",
                },
            )
            version_label = (
                f"v1.0-{commit_sha[:7]}"
                if created and commit_sha
                else _next_material_version(material)
            )
            if created and not commit_sha:
                version_label = "v1.0"
            _, ver_created = MaterialVersion.objects.get_or_create(
                material=material,
                version=version_label,
                defaults={
                    "file_path": file_path,
                    "changelog": summary,
                    "commit_sha": commit_sha,
                },
            )
            if ver_created:
                material.release_version = version_label
                material.save(update_fields=["release_version"])
                created_count += 1
    return created_count


def sync_course_releases(course: Course) -> int:
    client = get_gitea_client()
    releases_data = client.list_repo_releases(get_org_name(), course.slug)
    synced = 0
    for item in releases_data:
        tag_name = item.get("tag_name")
        if not tag_name:
            continue
        published_at = parse_datetime(item.get("published_at") or "")
        Release.objects.update_or_create(
            course=course,
            tag_name=tag_name,
            defaults={
                "title": item.get("name") or tag_name,
                "notes": item.get("body") or "",
                "archive_url": item.get("zipball_url")
                or _build_archive_url(course, tag_name),
                "is_prerelease": bool(item.get("prerelease", False)),
                "published_at": published_at or now(),
            },
        )
        synced += 1
    return synced


def upload_material_to_gitea(material: Material) -> Optional[dict]:
    if not material.file:
        return None
    course = material.course
    target_path = material.file_path or f"materials/{Path(material.file.name).name}"
    material.file.open("rb")
    try:
        content = material.file.read()
    finally:
        material.file.close()

    client = get_gitea_client()
    result = client.upload_file(
        owner=get_org_name(),
        repo=course.slug,
        path=target_path,
        content_bytes=content,
        message=f"Upload material: {material.title} ({material.release_version})",
    )
    if not material.file_path:
        material.file_path = target_path
        material.save(update_fields=["file_path"])
    return result


def sync_all_courses() -> dict[str, int]:
    stats = {"courses": 0, "releases": 0, "errors": 0}
    for course in Course.objects.all():
        try:
            sync_course_repository(course)
            stats["courses"] += 1
            stats["releases"] += sync_course_releases(course)
        except Exception:
            stats["errors"] += 1
    return stats
