#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Cách dùng: restore.sh [--yes] <file .dump> [file media .tar.gz]" >&2
    exit 2
}

ASSUME_YES=0
if [ "${1:-}" = "--yes" ]; then
    ASSUME_YES=1
    shift
fi

DB_FILE="${1:-}"
MEDIA_FILE="${2:-}"
[ -n "$DB_FILE" ] || usage
[ -f "$DB_FILE" ] || { echo "Không thấy $DB_FILE" >&2; exit 1; }
if [ -n "$MEDIA_FILE" ] && [ ! -f "$MEDIA_FILE" ]; then
    echo "Không thấy $MEDIA_FILE" >&2
    exit 1
fi

APP_DIR="${APP_DIR:-/srv/ticketdesk}"
DB_NAME="${DB_NAME:-ticketdesk}"
DB_USER="${DB_USER:-ticketdesk}"

DB_FILE="$(realpath "$DB_FILE")"
[ -z "$MEDIA_FILE" ] || MEDIA_FILE="$(realpath "$MEDIA_FILE")"

cd "$APP_DIR"

web_port=""
if [ -f .env ]; then
    web_port="$(grep '^WEB_PORT=' .env | cut -d= -f2- || true)"
fi
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:${web_port:-8000}/healthz/}"

compose() {
    docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"
}

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$*"
}

if [ "$ASSUME_YES" -ne 1 ]; then
    read -r -p "Ghi đè toàn bộ dữ liệu hiện tại bằng $DB_FILE? Gõ 'khoi phuc' để tiếp tục: " answer
    [ "$answer" = "khoi phuc" ] || { echo "Đã huỷ."; exit 1; }
fi

start=$(date +%s)

log "Dừng web, worker, beat"
compose stop web worker beat

log "Khôi phục cơ sở dữ liệu"
compose exec -T db pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --exit-on-error < "$DB_FILE"

if [ -n "$MEDIA_FILE" ]; then
    log "Khôi phục tệp đính kèm"
    compose run --rm --no-deps -T --entrypoint sh web \
        -c 'find /app/media -mindepth 1 -delete && tar xzf - -C /app' < "$MEDIA_FILE"
fi

log "Khởi động lại"
compose up -d --no-build

for _ in $(seq 1 20); do
    if curl -fs --max-time 5 "$HEALTH_URL" > /dev/null; then
        log "Khôi phục xong trong $(( $(date +%s) - start )) giây"
        exit 0
    fi
    sleep 3
done

log "Health check FAIL sau khi khôi phục"
exit 1
