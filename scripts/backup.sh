#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/srv/ticketdesk}"
BACKUP_DIR="${BACKUP_DIR:-/srv/backup}"
KEEP_DAYS="${KEEP_DAYS:-14}"
DB_NAME="${DB_NAME:-ticketdesk}"
DB_USER="${DB_USER:-ticketdesk}"

cd "$APP_DIR"

compose() {
    docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"
}

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$*"
}

mkdir -p "$BACKUP_DIR"
stamp="$(date +%F_%H%M)"
db_file="$BACKUP_DIR/ticketdesk_${stamp}.dump"
media_file="$BACKUP_DIR/media_${stamp}.tar.gz"

log "Sao lưu cơ sở dữ liệu -> $db_file"
compose exec -T db pg_dump -U "$DB_USER" -Fc "$DB_NAME" > "$db_file.part"
compose exec -T db pg_restore --list < "$db_file.part" > /dev/null
mv "$db_file.part" "$db_file"

log "Sao lưu tệp đính kèm -> $media_file"
compose exec -T web tar czf - -C /app media > "$media_file.part"
mv "$media_file.part" "$media_file"

find "$BACKUP_DIR" -name 'ticketdesk_*.dump' -mtime +"$KEEP_DAYS" -delete
find "$BACKUP_DIR" -name 'media_*.tar.gz' -mtime +"$KEEP_DAYS" -delete
find "$BACKUP_DIR" -name '*.part' -delete

log "Xong: $(du -h "$db_file" | cut -f1) CSDL, $(du -h "$media_file" | cut -f1) tệp đính kèm"
