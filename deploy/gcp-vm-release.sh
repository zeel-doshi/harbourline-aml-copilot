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
ENV_FILE=$(mktemp /run/harbourline-env.XXXXXX)
chmod 0600 "$ENV_FILE"
trap 'rm -rf -- "$DOCKER_CONFIG" "$ENV_FILE"' EXIT
gcloud auth print-access-token | docker login -u oauth2accesstoken --password-stdin "$registry" >/dev/null
docker pull "$image"
test "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" = "$revision"

uid=$(docker run --rm --entrypoint id "$image" -u)
gid=$(docker run --rm --entrypoint id "$image" -g)
chown -R "$uid:$gid" "$data"

project=$(curl -fsS -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/project/project-id || true)
ai_mode=off
if [[ -n "$project" ]] && primary=$(gcloud secrets versions access latest --secret=harbourline-groq-primary --project="$project" 2>/dev/null) && [[ -n "$primary" ]]; then
  printf 'GROQ_API_KEY=%s\n' "$primary" > "$ENV_FILE"
  if secondary=$(gcloud secrets versions access latest --secret=harbourline-groq-secondary --project="$project" 2>/dev/null) && [[ -n "$secondary" ]]; then
    printf 'GROQ_API_KEY_SECONDARY=%s\n' "$secondary" >> "$ENV_FILE"
  fi
  ai_mode=live
fi
demo_host=
if [[ -f /etc/harbourline/public-demo.conf ]]; then
  test "$(stat -c '%u:%a' /etc/harbourline/public-demo.conf)" = "0:600"
  read -r demo_host < /etc/harbourline/public-demo.conf
  [[ "$demo_host" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]]
  printf 'HARBOURLINE_PUBLIC_DEMO_HOST=%s\n' "$demo_host" >> "$ENV_FILE"
fi

verify() {
  local n
  for n in {1..30}; do
    if curl --max-time 2 -fsS http://127.0.0.1:8000/api/health >/dev/null; then
      break
    fi
    sleep 1
  done
  curl --max-time 2 -fsS http://127.0.0.1:8000/api/health | jq -e '.status=="ok"' >/dev/null || return 1
  curl --max-time 2 -fsS http://127.0.0.1:8000/api/auth/config | jq -e '.demo_enabled==false' >/dev/null || return 1
  test "$(curl --max-time 2 -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/me)" = 401 || return 1
  if [[ -n "$demo_host" ]]; then
    curl --max-time 2 -fsS -H "Host: $demo_host" http://127.0.0.1:8000/api/auth/config |
      jq -e '.demo_enabled==true' >/dev/null || return 1
  fi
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
    --env-file "$ENV_FILE" \
    -e HARBOURLINE_ENV=local-synthetic \
    -e DEMO_MODE=false \
    -e HARBOURLINE_AI_MODE="$ai_mode" \
    -e HARBOURLINE_ASSISTANT_PROVIDER=groq \
    -e HARBOURLINE_ASSISTANT_MODEL=openai/gpt-oss-20b \
    -e HARBOURLINE_ASSISTANT_INPUT_USD_PER_MILLION=0.075 \
    -e HARBOURLINE_ASSISTANT_OUTPUT_USD_PER_MILLION=0.30 \
    -e HARBOURLINE_GROQ_FREE_TIER_DEMO=true \
    -e HARBOURLINE_DAILY_BUDGET_USD=0.25 \
    -e HARBOURLINE_DAILY_CALL_LIMIT=60 \
    "$image" && verify; then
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
