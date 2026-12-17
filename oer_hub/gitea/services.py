import base64
import hashlib
import hmac
import os
import re
from pathlib import Path, PurePosixPath
from typing import Optional

from catalog.models import Discipline, Material, MaterialVersion
from catalog.text_extract import extract_search_text
from catalog.validators import next_patch_version
from django.contrib.auth import get_user_model
from users.models import Profile, Role

from gitea.client import GiteaAPIError, GiteaClient

TEXT_EXTENSIONS = (
    "adoc",
    "bash",
    "bat",
    "bib",
    "c",
    "cfg",
    "conf",
    "cpp",
    "css",
    "csv",
    "go",
    "h",
    "hpp",
    "htm",
    "html",
    "ini",
    "ipynb",
    "java",
    "js",
    "json",
    "jsonl",
    "jsx",
    "log",
    "markdown",
    "md",
    "mjs",
    "php",
    "properties",
    "py",
    "rb",
    "rs",
    "rst",
    "scss",
    "sh",
    "sql",
    "svg",
    "tex",
    "toml",
    "ts",
    "tsv",
    "tsx",
    "txt",
    "xml",
    "yaml",
    "yml",
    "zsh",
)
LFS_ATTRIBUTES_START = "# BEGIN OER HUB LFS"
LFS_ATTRIBUTES_END = "# END OER HUB LFS"


def text_attribute_pattern(extension):
    letters = "".join(f"[{letter.lower()}{letter.upper()}]" for letter in extension)
    return f"*.{letters} -filter diff merge text"


LFS_ATTRIBUTES = "\n".join(
    [
        LFS_ATTRIBUTES_START,
        "* filter=lfs diff=lfs merge=lfs -text",
        ".gitattributes -filter diff merge text",
        ".gitignore -filter diff merge text",
        "README -filter diff merge text",
        "LICENSE -filter diff merge text",
        "Makefile -filter diff merge text",
        *(text_attribute_pattern(extension) for extension in TEXT_EXTENSIONS),
        LFS_ATTRIBUTES_END,
        "",
    ]
)


def uses_lfs(path):
    name = PurePosixPath(path).name
    return name not in {
        ".gitattributes",
        ".gitignore",
        "README",
        "LICENSE",
        "Makefile",
    } and (Path(name).suffix.lower().lstrip(".") not in TEXT_EXTENSIONS)


def is_lfs_pointer(info, data):
    content = base64.b64decode(info.get("content", ""))
    match = re.fullmatch(
        rb"version https://git-lfs.github.com/spec/v1\n"
        rb"oid sha256:([0-9a-f]{64})\nsize ([0-9]+)\n?",
        content,
    )
    return bool(
        match
        and match.group(1).decode("ascii") == hashlib.sha256(data).hexdigest()
        and int(match.group(2)) == len(data)
    )


def ensure_lfs_attributes(client, owner, repo):
    try:
        info = client.get_file_info(owner, repo, ".gitattributes")
        original = base64.b64decode(info.get("content", "")).decode("utf-8")
    except GiteaAPIError as exc:
        if exc.status_code != 404:
            raise
        original = ""
    current = original
    if LFS_ATTRIBUTES_START in current:
        prefix, rest = current.split(LFS_ATTRIBUTES_START, 1)
        if LFS_ATTRIBUTES_END not in rest:
            raise ValueError("Незакрытый блок LFS в .gitattributes")
        _, suffix = rest.split(LFS_ATTRIBUTES_END, 1)
        current = (prefix.rstrip() + "\n" + suffix.lstrip()).strip()
    desired = (current + "\n\n" if current else "") + LFS_ATTRIBUTES
    if desired != original:
        client.upload_file(
            owner,
            repo,
            ".gitattributes",
            desired.encode("utf-8"),
            "Настроено хранение бинарных файлов в Git LFS",
        )


def get_gitea_client():
    return GiteaClient()


def get_org_name():
    return os.getenv("GITEA_ORG_NAME", "department-oer")


def get_external_base_url():
    return os.getenv("GITEA_EXTERNAL_URL", "http://localhost:3000").rstrip("/")


def get_webhook_secret():
    return os.getenv("GITEA_WEBHOOK_SECRET", "")


def verify_webhook_signature(
    body: bytes, signature: str, secret: Optional[str] = None
) -> bool:
    key = get_webhook_secret() if secret is None else secret
    if not key:
        return True
    if not signature:
        return False
    expected = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def grant_discipline_access(discipline, user, permission="write"):
    if user.username:
        return get_gitea_client().add_repo_collaborator(
            owner=get_org_name(),
            repo=discipline.slug,
            username=user.username,
            permission=permission,
        )
    return None


def sync_discipline_repository(discipline):
    client = get_gitea_client()
    org = get_org_name()
    repo = client.ensure_org_repo(
        org=org,
        name=discipline.slug,
        description=discipline.description or discipline.name,
    )
    ensure_lfs_attributes(client, org, discipline.slug)
    base = f"{get_external_base_url()}/{org}/{discipline.slug}"
    discipline.git_repository_url = base
    discipline.git_clone_url = f"{base}.git"
    discipline.save(update_fields=["git_repository_url", "git_clone_url"])
    webhook_url = os.getenv("GITEA_WEBHOOK_URL", "")
    if webhook_url:
        hooks = client.list_repo_hooks(org, discipline.slug)
        if not any(
            (hook.get("config") or {}).get("url") == webhook_url for hook in hooks
        ):
            client.create_repo_webhook(
                org, discipline.slug, webhook_url, get_webhook_secret()
            )
    for profile in Profile.objects.filter(
        role__in=[Role.TEACHER, Role.ADMIN], user__is_superuser=False
    ).select_related("user"):
        client.add_repo_collaborator(
            owner=org,
            repo=discipline.slug,
            username=profile.user.username,
            permission="write",
        )
    return repo


def material_git_path(material):
    prefix = f"sem{material.semester}" if material.semester is not None else "common"
    folder = material.folder.strip("/")
    filename = PurePosixPath(material.file.name).name
    parts = [prefix]
    if folder:
        parts.extend(folder.split("/"))
    parts.append(f"{material.slug}-{filename}")
    return "/".join(parts)


def upload_material_to_gitea(material, version=None):
    if not material.file:
        return None
    path = material.file_path or material_git_path(material)
    if material.file_path != path:
        material.file_path = path
        material.save(update_fields=["file_path"])
    if version and version.file_path != path:
        version.file_path = path
        version.save(update_fields=["file_path"])
    material.file.open("rb")
    try:
        data = material.file.read()
    finally:
        material.file.close()
    client = get_gitea_client()
    ensure_lfs_attributes(client, get_org_name(), material.discipline.slug)
    result = client.upload_file(
        owner=get_org_name(),
        repo=material.discipline.slug,
        path=path,
        content_bytes=data,
        message=f"Материал: {material.title} ({material.current_version})",
    )
    if uses_lfs(path):
        info = client.get_file_info(
            get_org_name(), material.discipline.slug, path, ref="main"
        )
        if not is_lfs_pointer(info, data):
            raise RuntimeError("Gitea не сохранила бинарный файл в Git LFS.")
    if version:
        version.commit_sha = (result.get("commit") or {}).get("sha", "")
        version.save(update_fields=["commit_sha"])
    return result


def process_push_event(payload):
    slug = (payload.get("repository") or {}).get("name")
    discipline = Discipline.objects.filter(slug=slug).first()
    if not discipline:
        return 0
    pusher = payload.get("pusher") or payload.get("sender") or {}
    if not isinstance(pusher, dict):
        pusher = {}
    username = pusher.get("username") or pusher.get("login") or ""
    actor = (
        get_user_model().objects.filter(username=username).first() if username else None
    )
    count = 0
    for commit in payload.get("commits") or []:
        sha = commit.get("id") or ""
        summary = (commit.get("message") or "Обновление в Git").splitlines()[0]
        if summary.startswith("OER-LFS-MIGRATION:"):
            continue
        paths = list(commit.get("added") or []) + list(commit.get("modified") or [])
        for path in dict.fromkeys(paths):
            if not isinstance(path, str) or not path or path.startswith("/"):
                continue
            parts = PurePosixPath(path).parts
            if ".." in parts:
                continue
            match = re.fullmatch(r"sem([1-9][0-9]*)", parts[0])
            if not match and parts[0] != "common":
                continue
            semester = int(match.group(1)) if match else None
            if semester and semester > 99:
                continue
            folder_parts = parts[1:-1] if match or parts[0] == "common" else parts[:-1]
            folder = "/".join(folder_parts)
            material = Material.objects.filter(
                discipline=discipline, file_path=path
            ).first()
            if not material:
                material = Material.objects.create(
                    discipline=discipline,
                    title=parts[-1],
                    semester=semester,
                    folder=folder,
                    file_path=path,
                    created_by=actor,
                )
            if sha and material.versions.filter(commit_sha=sha).exists():
                continue
            web_upload = re.fullmatch(
                r"Материал: .* \((v[0-9]+\.[0-9]+\.[0-9]+)\)", summary
            )
            if web_upload:
                local_version = (
                    material.versions.filter(version=web_upload.group(1))
                    .exclude(file="")
                    .first()
                )
                if local_version:
                    if not local_version.commit_sha:
                        local_version.commit_sha = sha
                        local_version.save(update_fields=["commit_sha"])
                    continue
            version = (
                next_patch_version(material.current_version_label)
                if material.versions.exists()
                else "v1.0.0"
            )
            MaterialVersion.objects.create(
                material=material,
                version=version,
                file_path=path,
                commit_sha=sha,
                changelog=summary,
                created_by=actor,
            )
            material.current_version = version
            try:
                data = get_gitea_client().get_media_bytes(
                    get_org_name(), discipline.slug, path, ref=sha
                )
                material.search_text = extract_search_text(path, data)
            except Exception:
                pass
            material.save(update_fields=["current_version", "search_text"])
            count += 1
    return count


def sync_all_disciplines():
    stats = {"disciplines": 0, "errors": 0}
    for discipline in Discipline.objects.all():
        try:
            sync_discipline_repository(discipline)
            stats["disciplines"] += 1
        except Exception:
            stats["errors"] += 1
    return stats
