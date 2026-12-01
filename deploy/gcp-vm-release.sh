#!/usr/bin/env bash
# Install root-owned on the dedicated VM as /usr/local/sbin/harbourline-release.
set -euo pipefail

image=${1:?Provide the immutable GAR image reference}
revision=${2:?Provide the verified Git commit}
[[ $EUID == 0 && $# == 2 ]]
[[ $image =~ ^asia-south1-docker\.pkg\.dev/[a-z0-9-]+/harbourline-registry/harbourline-aml-copilot@sha256:[0-9a-f]{64}$ ]]
[[ $revision =~ ^[0-9a-f]{40}$ ]]

name=harbourline-aml-copilot
data=/srv/harbourline/app
registry=${image%%/*}
mountpoint -q /srv/harbourline
test -d "$data"
export DOCKER_CONFIG
DOCKER_CONFIG=$(mktemp -d /run/harbourline-docker.XXXXXX)
trap 'rm -rf -- "$DOCKER_CONFIG"' EXIT
gcloud auth print-access-token | docker login -u oauth2accesstoken --password-stdin "$registry" >/dev/null
docker pull "$image"
test "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" = "$revision"

verify() {
  local n
  for n in {1..30}; do
    if curl --max-time 2 -fsS http://127.0.0.1:8000/api/health >/dev/null; then
      break
    fi
    sleep 1
  done
  curl --max-time 2 -fsS http://127.0.0.1:8000/api/health | jq -e '.status=="ok"' >/dev/null
  curl --max-time 2 -fsS http://127.0.0.1:8000/api/auth/config | jq -e '.demo_enabled==false' >/dev/null
  test "$(curl --max-time 2 -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/me)" = 401
  docker exec "$name" python -c 'import sqlite3; d=sqlite3.connect("file:/app/.local/harbourline.sqlite3?mode=ro",uri=True); assert d.execute("pragma quick_check").fetchone()[0]=="ok"; assert d.execute("select count(*) from alerts").fetchone()[0]==30'
}

# Preserve the previous verified container for rollback until the new image passes.
if docker container inspect "$name" >/dev/null 2>&1; then
  docker stop "$name"
  docker rename "$name" "$name-rollback"
fi
if docker run -d --name "$name" --network host --restart unless-stopped --read-only \
    --tmpfs /tmp --security-opt no-new-privileges --cap-drop ALL \
    --mount "type=bind,source=$data,target=/app/.local" \
    -e DEMO_MODE=false -e HARBOURLINE_AI_MODE=off "$image" && verify; then
  if docker container inspect "$name-rollback" >/dev/null 2>&1; then
    docker rm "$name-rollback"
  fi
else
  if docker container inspect "$name" >/dev/null 2>&1; then
    docker rm -f "$name"
  fi
  if docker container inspect "$name-rollback" >/dev/null 2>&1; then
    docker rename "$name-rollback" "$name"
    docker start "$name"
  fi
  exit 1
fi
