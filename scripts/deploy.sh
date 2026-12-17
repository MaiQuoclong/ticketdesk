#!/usr/bin/env bash
set -euo pipefail

TAG="${1:?Cách dùng: deploy.sh <tag image, ví dụ sha-abc1234>}"
if [[ ! "$TAG" =~ ^[A-Za-z0-9._-]+$ ]]; then
    echo "Tag image không hợp lệ: $TAG" >&2
    exit 1
fi
APP_DIR="${APP_DIR:-/srv/ticketdesk}"
IMAGE_REPO="${IMAGE_REPO:-ghcr.io/maiquoclong/ticketdesk}"
HEALTH_TRIES="${HEALTH_TRIES:-20}"
BACKUP_BEFORE_MIGRATE="${BACKUP_BEFORE_MIGRATE:-1}"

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

web_port="$(grep '^WEB_PORT=' .env | cut -d= -f2- || true)"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:${web_port:-8000}/healthz/}"

previous="$(grep '^APP_IMAGE=' .env | cut -d= -f2- || true)"
image="${IMAGE_REPO}:${TAG}"
log "Deploy $image (bản đang chạy: ${previous:-chưa có})"

export APP_IMAGE="$image" SENTRY_RELEASE="$TAG"

log "Tải image"
if ! docker pull "$image"; then
    docker image inspect "$image" > /dev/null || { log "Không tải được $image"; exit 1; }
    log "Không pull được, dùng image $image có sẵn trên máy"
fi

db_running="$(compose ps -q --status running db 2> /dev/null || true)"
if [ "$BACKUP_BEFORE_MIGRATE" = "1" ] && [ -n "$previous" ] && [ -n "$db_running" ]; then
    log "Sao lưu trước khi migration"
    bash "$APP_DIR/scripts/backup.sh"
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
if [ -n "$previous" ]; then
    log "Rollback: bash scripts/deploy.sh ${previous##*:}"
else
    log "Đây là lần deploy đầu, chưa có bản cũ để rollback"
fi
compose ps
compose logs --tail 50 web
exit 1
