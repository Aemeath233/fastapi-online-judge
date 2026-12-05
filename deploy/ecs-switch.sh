#!/usr/bin/env bash
# Runs on the ECS host, under systemd, so a Workbench disconnect cannot strand the switch.
set -euo pipefail
umask 077
root=$1 release=$2 revision=$3 tag=$4 manifest_checksum=$5 public_origin=${6:-}
exec > "$release/deploy.log" 2>&1
changed=false

compose() {
  docker compose -p fastapi-oj --env-file "$root/production.env" -f compose.prod.yml -f compose.ecs.yml "$@"
}

install_override() {
  local next
  next=$(mktemp .compose-ecs.XXXXXXXX) || return
  install -m "$override_mode" "$1" "$next" || return
  mv -f -- "$next" compose.ecs.yml
}

start_services() {
  # Drain the queue services while the web entry point is still up.
  local opts=(up -d --no-deps --no-build --pull never --wait --wait-timeout 45)
  compose "${opts[@]}" --timeout 10 dispatcher || return
  compose "${opts[@]}" --timeout 120 worker || return
  compose "${opts[@]}" --timeout 15 backend nginx
}

verify() {
  local address nginx worker expected actual
  address=$(compose port nginx 80) || return
  [[ $address =~ ^127\.0\.0\.1:[0-9]+$ ]] || return
  curl --fail --silent --show-error --retry 4 --retry-all-errors --retry-delay 1 --max-time 8 \
    "http://$address/api/v1/health/ready" || return
  echo
  worker=$(compose ps -q worker) || return
  docker exec "$worker" celery -A app.tasks.celery_app inspect ping --timeout=5 | grep 'pong' || return
  if [[ -n $public_origin ]]; then
    nginx=$(compose ps -q nginx) || return
    expected=$(docker exec "$nginx" sha256sum /usr/share/nginx/html/index.html | cut -d ' ' -f 1) || return
    actual=$(curl --fail --silent --show-error --retry 4 --retry-all-errors --retry-delay 1 --max-time 8 \
      "$public_origin/" | sha256sum | cut -d ' ' -f 1) || return
    [[ $actual == "$expected" ]] || return
    curl --fail --silent --show-error --max-time 8 "$public_origin/api/v1/health/ready" || return
    echo
  fi
  local api
  api=$(compose ps -q backend) || return
  docker exec -i "$api" python - < "$release/smoke.py" || return
  echo 'Web entry point and real Worker/go-judge execution verified.'
}

on_failure() {
  local exit_code=$?
  if [[ $exit_code == 0 ]]; then return; fi
  set +e
  local outcome=failed
  echo "Release failed with exit $exit_code."
  if $changed; then
    outcome=rollback-failed
    if install_override "$release/compose.ecs.rollback.yml" && start_services; then
      outcome=rolled-back-unverified
      if verify; then outcome=rolled-back; fi
    fi
  fi
  echo "$outcome" > "$release/result"
}
trap on_failure EXIT
exec 9> "$root/oj-deployment.lock"
flock -n 9
echo "Preparing $revision at $(date -Iseconds)."
printf '%s  %s\n' "$manifest_checksum" "$release/release.json" | sha256sum --check --status
provenance=$(python3 - "$release" "$revision" <<'PY'
import hashlib
import json
import re
import sys
from pathlib import Path

release = Path(sys.argv[1])
manifest = json.loads((release / "release.json").read_text())
if manifest["revision"] != sys.argv[2]:
    raise SystemExit("Release revision mismatch.")
for name in ("switch.sh", "smoke.py", "retention.py"):
    if hashlib.sha256((release / name).read_bytes()).hexdigest() != manifest["files"][name]:
        raise SystemExit("Release script checksum mismatch.")
for name, size in (("previous_revision", 40), ("source_archive_sha256", 64), ("images_sha256", 64)):
    value = manifest[name]
    if not re.fullmatch(f"[0-9a-f]{{{size}}}", value):
        raise SystemExit("Invalid release provenance.")
    print(value)
size = manifest["image_bytes"]
if type(size) is not int or not 0 < size < 10**13:
    raise SystemExit("Invalid expected image size.")
print(size)
PY
)
mapfile -t verified <<< "$provenance"
previous_revision=${verified[0]}
source_checksum=${verified[1]}
checksum=${verified[2]}
image_bytes=${verified[3]}
[[ $tag == "ecs-$revision" ]]

check_space() {
  local target=$1 required=$2 space
  space=$(df -PB1 -- "$target" | tail -1 | awk '{print $4}') || return
  if [[ ! $space =~ ^[0-9]+$ || $space -lt $required ]]; then
    echo 'Insufficient disk space for this release.'
    return 1
  fi
}

docker_root=$(docker info --format '{{.DockerRootDir}}')


backend=$(docker ps -q --filter label=com.docker.compose.project=fastapi-oj --filter label=com.docker.compose.service=backend)
[[ -n $backend ]]
project_dir=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$backend")
case "$project_dir/" in
  "$root/releases/"*) ;;
  *) echo 'The running OJ does not use a release directory under the configured root.'; exit 1 ;;
esac
cd "$project_dir"
[[ -f compose.prod.yml && -f compose.ecs.yml ]]
running_revision=$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$backend")
if [[ $running_revision != "$previous_revision" ]]; then
  echo 'The active revision changed while this release was prepared. Re-run preflight.'
  exit 1
fi
override_mode=$(stat -c '%a' compose.ecs.yml)
printf '%s  %s\n' "$checksum" "$release/images.tar.gz" | sha256sum --check --status

same_release=true
for service in backend dispatcher worker nginx; do
  container=$(compose ps -q "$service")
  if [[ -z $container ]] || [[ $(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container") != "$revision" ]]; then
    same_release=false
    break
  fi
done
if $same_release; then
  verify
  unlink "$release/images.tar.gz"
  echo 'This source revision is already running.'
  echo ok > "$release/result"
  exit 0
fi

check_space "$docker_root" "$((image_bytes + 512 * 1024 * 1024))"
docker load --quiet --input "$release/images.tar.gz"
for name in backend frontend; do
  [[ $(docker image inspect -f '{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}} {{index .Config.Labels "io.fastapi-oj.source-archive-sha256"}} {{index .Config.Labels "io.fastapi-oj.ecs-managed"}}' "fastapi-oj-$name:$tag") == "amd64 $revision $source_checksum true" ]]
done
unlink "$release/images.tar.gz"
db_revision=$(docker exec "$backend" alembic current | awk 'NF {print $1}')
image_revision=$(docker run --rm --network none "fastapi-oj-backend:$tag" alembic heads | awk 'NF {print $1}')
if [[ -z $image_revision || $db_revision != "$image_revision" ]]; then
  echo "Database revision $db_revision differs from image revision $image_revision. Use the migration deployment procedure."
  exit 1
fi

cp -- compose.ecs.yml "$release/compose.ecs.rollback.yml"
# Keep the existing override and verify that its resolved configuration changes only image references.
python3 - "$root" "$release" "$tag" <<'PY'
import json
import re
import subprocess
import sys
from pathlib import Path

root, release, tag = sys.argv[1:]
images = {name: f"fastapi-oj-backend:{tag}" for name in ("backend", "migrate", "dispatcher", "worker")}
images["nginx"] = f"fastapi-oj-frontend:{tag}"
lines = Path("compose.ecs.yml").read_text().splitlines()
start = lines.index("services:") + 1
end = next((i for i in range(start, len(lines)) if re.match(r"^[\w-]+:", lines[i])), len(lines))
headers = [i for i in range(start, end) if re.fullmatch(r"  [\w-]+:\s*(?:#.*)?", lines[i])]
seen = set()
for first, last in reversed(list(zip(headers, [*headers[1:], end]))):
    service = lines[first].split(":", 1)[0].strip()
    if service in images:
        row = next((i for i in range(first + 1, last) if re.match(r"^    image:", lines[i])), None)
        replacement = f"    image: {images[service]}"
        if row is None:
            lines.insert(first + 1, replacement)
            end += 1
        else:
            lines[row] = replacement
        seen.add(service)
for service in sorted(images.keys() - seen):
    lines[end:end] = [f"  {service}:", f"    image: {images[service]}"]
    end += 2

candidate = Path(release, "compose.ecs.next.yml")
candidate.write_text("\n".join(lines) + "\n")
base = ["docker", "compose", "-p", "fastapi-oj", "--env-file", f"{root}/production.env", "-f", "compose.prod.yml"]

def config(override):
    return json.loads(subprocess.check_output([*base, "-f", override, "config", "--format", "json"]))

expected = config("compose.ecs.yml")
for service, image in images.items():
    expected["services"][service]["image"] = image
if config(str(candidate)) != expected:
    raise SystemExit("Expected only the OJ image references to change.")
PY

backup_volume=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data/backups"}}{{.Name}}{{end}}{{end}}' "$backend")
[[ -n $backup_volume ]]
[[ $(docker volume inspect -f '{{index .Labels "com.docker.compose.project"}}/{{index .Labels "com.docker.compose.volume"}}' "$backup_volume") == 'fastapi-oj/backups' ]]
backup_dir=$(docker volume inspect -f '{{.Mountpoint}}' "$backup_volume")
postgres=$(compose ps -q postgres)
db_bytes=$(docker exec "$postgres" sh -c 'psql -XAt -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select pg_database_size(current_database())"')
data_bytes=$(docker exec "$backend" du -sb /data/testdata | awk '{print $1}')
[[ $db_bytes =~ ^[0-9]+$ && $data_bytes =~ ^[0-9]+$ ]]
check_space "$backup_dir" "$((2 * (db_bytes + data_bytes) + 512 * 1024 * 1024))"
rollback_images=()
for service in backend dispatcher worker nginx; do
  container=$(compose ps -q "$service")
  rollback_images+=("$(docker inspect -f '{{.Config.Image}}' "$container")")
done
backup_stamp=$(date -u +%Y%m%dT%H%M%SZ)
docker exec "$backend" python -m app.backup create --backup-root /data/backups \
  --stamp "$backup_stamp" --retention-days 0 > "$release/backup.log" 2>&1
echo "Backup completed $backup_stamp."

protected=(postgres redis judge judge-proxy)
before=()
for service in "${protected[@]}"; do
  id=$(compose ps -q "$service")
  [[ -n $id ]]
  before+=("$id")
done
cmp -s compose.ecs.yml "$release/compose.ecs.rollback.yml"
changed=true
install_override "$release/compose.ecs.next.yml"
start_services
for index in "${!protected[@]}"; do
  [[ $(compose ps -q "${protected[$index]}") == "${before[$index]}" ]]
done
for service in backend dispatcher worker nginx; do
  container=$(compose ps -q "$service")
  [[ $(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container") == "$revision" ]]
done
verify
# Retention failures do not invalidate a successfully verified release.
if ! docker exec "$(compose ps -q backend)" python -c 'from pathlib import Path; import sys; from app.backup.create import prune_backups; root=Path("/data/backups"); print("Expired OJ backups removed:", prune_backups(root, 14, root / sys.argv[1], same_target_only=True, minimum_to_keep=3))' "$backup_stamp"; then
  echo 'Backup retention deferred.'
fi
if ! python3 "$release/retention.py" "${rollback_images[@]}"; then
  echo 'Image retention deferred.'
fi
echo "Release ready at $(date -Iseconds)."
echo ok > "$release/result"
