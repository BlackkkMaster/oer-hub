#!/bin/sh
# Run from the repository root with web-prod and gitea stopped and db running.
set -eu
umask 077
destination=${1:?Usage: sh scripts/backup.sh /absolute/path/to/new-directory}
case "$destination" in
    /*) ;;
    *) echo "Use an absolute backup path." >&2; exit 1 ;;
esac
compose() { docker compose --profile prod "$@"; }
stopped_id() {
    id=$(compose ps --all -q "$1")
    if [ -z "$id" ] || [ "$(docker inspect -f '{{.State.Status}}' "$id")" != exited ]; then
        echo "Stop $1 before creating the backup." >&2
        exit 1
    fi
    echo "$id"
}
web=$(stopped_id web-prod)
gitea=$(stopped_id gitea)
mkdir "$destination"
compose exec -T db sh -ec 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$destination/catalog.dump"
compose exec -T db pg_restore --list < "$destination/catalog.dump" > /dev/null
docker cp "$web:/app/oer_hub/media/." - > "$destination/media.tar"
docker cp "$gitea:/var/lib/gitea/." - > "$destination/gitea.tar"
docker cp "$gitea:/etc/gitea/." - > "$destination/gitea-config.tar"
cd "$destination"
for archive in *.tar; do
    tar -tf "$archive" > /dev/null
done
if command -v sha256sum > /dev/null; then
    sha256sum catalog.dump *.tar > SHA256SUMS.tmp
else
    shasum -a 256 catalog.dump *.tar > SHA256SUMS.tmp
fi
mv SHA256SUMS.tmp SHA256SUMS
echo "Backup complete: $destination"
