import os
from typing import Optional

from gitea.client import GiteaClient


def get_gitea_client() -> GiteaClient:
    return GiteaClient()


def get_org_name() -> str:
    return os.getenv("GITEA_ORG_NAME", "department-oer")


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

    external_base = os.getenv("GITEA_EXTERNAL_URL", "http://localhost:3000").rstrip("/")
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
