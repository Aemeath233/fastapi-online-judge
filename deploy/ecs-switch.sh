#!/usr/bin/env bash
# Runs on the ECS host, under systemd, so a Workbench disconnect cannot strand the switch.
set -euo pipefail
umask 077
root=$1 release=$2 revision=$3 tag=$4 checksum=$5 public_origin=${6:-}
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
  echo 'Web entry point and Worker verified.'
}

on_failure() {
  local exit_code=$?
  if [[ $exit_code == 0 ]]; then return; fi
  set +e
  local outcome=failed
  echo "Release failed with exit $exit_code."
  if $changed; then
    outcome=rollback-failed
    if install_override "$release/compose.ecs.rollback.yml" && start_services && verify; then
      outcome=rolled-back
    fi
  fi
  echo "$outcome" > "$release/result"
}
trap on_failure EXIT
exec 9> "$root/oj-deployment.lock"
flock -n 9
echo "Preparing $revision at $(date -Iseconds)."

backend=$(docker ps -q --filter label=com.docker.compose.project=fastapi-oj --filter label=com.docker.compose.service=backend)
[[ -n $backend ]]
project_dir=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$backend")
case "$project_dir/" in
  "$root/releases/"*) ;;
  *) echo 'The running OJ does not use a release directory under the configured root.'; exit 1 ;;
esac
cd "$project_dir"
[[ -f compose.prod.yml && -f compose.ecs.yml ]]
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

docker load --quiet --input "$release/images.tar.gz"
for name in backend frontend; do
  [[ $(docker image inspect -f '{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}}' "fastapi-oj-$name:$tag") == "amd64 $revision" ]]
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
echo "Release ready at $(date -Iseconds)."
echo ok > "$release/result"
