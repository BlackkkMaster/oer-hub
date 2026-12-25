#!/bin/sh
# Only for a fresh Compose installation. Never merge into an existing catalog.
set -eu
source_dir=${1:?Usage: sh scripts/restore.sh /absolute/path/to/backup}
compose() { docker compose --profile prod "$@"; }
created_id() {
    id=$(compose ps --all -q "$1")
    if [ -z "$id" ] || [ "$(docker inspect -f '{{.State.Status}}' "$id")" != created ]; then
        echo "Expected a new, never started $1 container." >&2
        exit 1
    fi
    echo "$id"
}
(
    cd "$source_dir"
    if command -v sha256sum > /dev/null; then
        sha256sum -c SHA256SUMS
    else
        shasum -a 256 -c SHA256SUMS
    fi
)
web=$(created_id web-prod)
gitea=$(created_id gitea)
image=$(docker inspect -f '{{.Image}}' "$web")
docker run --rm --network none --volumes-from "$web:ro" --volumes-from "$gitea:ro" \
    --user 0 --entrypoint python "$image" -c '
from pathlib import Path
for directory in ("/app/oer_hub/media", "/var/lib/gitea", "/etc/gitea"):
    if any(Path(directory).iterdir()):
        raise SystemExit(f"Refusing to overwrite {directory}")
'
compose exec -T db sh -ec 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --single-transaction' < "$source_dir/catalog.dump"
docker cp -a - "$web:/app/oer_hub/media/" < "$source_dir/media.tar"
docker cp -a - "$gitea:/var/lib/gitea/" < "$source_dir/gitea.tar"
docker cp -a - "$gitea:/etc/gitea/" < "$source_dir/gitea-config.tar"
