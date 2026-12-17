import re

from django.core.exceptions import ValidationError

SEMVER_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$")


def parse_semver(value: str) -> tuple[int, int, int]:
    raw = (value or "").strip()
    match = SEMVER_RE.match(raw)
    if not match:
        raise ValidationError(
            "Укажите версию в формате vX.Y.Z (например, v1.0.0, 1.0.1 или v1.2)."
        )
    major = int(match.group(1))
    minor = int(match.group(2) or 0)
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def normalize_semver(value: str) -> str:
    major, minor, patch = parse_semver(value)
    return f"v{major}.{minor}.{patch}"


def next_patch_version(value: str) -> str:
    try:
        major, minor, patch = parse_semver(value)
    except ValidationError:
        return "v1.0.1"
    return f"v{major}.{minor}.{patch + 1}"


def validate_semver(value: str) -> None:
    parse_semver(value)


def semver_sort_key(version_obj):
    timestamp = version_obj.created_at.timestamp() if version_obj.created_at else 0.0
    pk = version_obj.pk or 0
    try:
        parsed = parse_semver(version_obj.version)
        return (1, parsed, timestamp, pk)
    except ValidationError:
        return (0, (0, 0, 0), timestamp, pk)
