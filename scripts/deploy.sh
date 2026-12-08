#!/usr/bin/env bash
set -euo pipefail

TAG="${1:?Cách dùng: deploy.sh <tag image, ví dụ sha-abc1234>}"
APP_DIR="${APP_DIR:-/srv/ticketdesk}"
IMAGE_REPO="${IMAGE_REPO:-ghcr.io/maiquoclong/ticketdesk}"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:8000/healthz/}"
HEALTH_TRIES="${HEALTH_TRIES:-20}"

cd "$APP_DIR"

compose() {
    docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"
}

set_env() {
    local key="$1" value="$2"
    if grep -q "^${key}=" .env; then
        sed -i "s|^${key}=.*|${key}=${value}|" .env
    else
        printf '%s=%s\n' "$key" "$value" >> .env
    fi
}

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$*"
}

[ -f .env ] || { log "Thiếu $APP_DIR/.env"; exit 1; }

previous="$(grep '^APP_IMAGE=' .env | cut -d= -f2- || true)"
image="${IMAGE_REPO}:${TAG}"
log "Deploy $image (bản đang chạy: ${previous:-chưa có})"

export APP_IMAGE="$image" SENTRY_RELEASE="$TAG"

log "Tải image"
if ! docker pull "$image"; then
    docker image inspect "$image" > /dev/null || { log "Không tải được $image"; exit 1; }
    log "Không pull được, dùng image $image có sẵn trên máy"
fi

log "Chạy migration"
compose run --rm migrate

set_env APP_IMAGE "$image"
set_env SENTRY_RELEASE "$TAG"

log "Khởi động lại dịch vụ"
compose up -d --no-build --remove-orphans

for i in $(seq 1 "$HEALTH_TRIES"); do
    if curl -fs --max-time 5 "$HEALTH_URL" > /dev/null; then
        log "Health check OK sau $i lần thử"
        echo "$(date '+%F %T') $image" >> deploy_history.log
        docker image prune -f > /dev/null
        exit 0
    fi
    sleep 3
done

log "Health check FAIL: $HEALTH_URL"
log "Rollback: bash scripts/deploy.sh ${previous##*:}"
compose ps
compose logs --tail 50 web
exit 1
