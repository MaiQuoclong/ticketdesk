# Runbook vận hành TicketDesk

Dùng khi deploy, rollback, xem log và xử lý sự cố trên production. Cách dựng server từ đầu: [deploy_week11.md](deploy_week11.md).

## 1. Thông tin hệ thống

| Mục | Giá trị |
|---|---|
| Địa chỉ | https://ticketdesk-long.duckdns.org (kiểm tra sống: `/healthz/`) |
| Server | VPS Ubuntu 26.04 LTS, user `deploy`, đăng nhập bằng SSH key |
| Thư mục | `/srv/ticketdesk` (compose, `.env`, `scripts/`), `/srv/backup` (bản sao lưu) |
| Image | `ghcr.io/maiquoclong/ticketdesk:sha-<7 ký tự commit>` |
| Secret | `.env` trên VPS (chmod 600), secret `SSH_*` trong GitHub Actions secrets; không có trong repo |
| Giám sát | Sentry (lỗi), UptimeRobot (`/healthz/` mỗi 5 phút), email cảnh báo |
| Người phụ trách | Mai Quốc Long |

Mọi lệnh dưới đây chạy trong `/srv/ticketdesk`. Viết tắt:

```bash
alias dc='docker compose -f docker-compose.yml -f docker-compose.prod.yml'
```

## 2. Deploy và rollback

- **Bình thường:** merge vào `main`, GitHub Actions tự deploy. Xem kết quả ở tab Actions, job “Deploy lên VPS”.
- **Bằng tay:** `bash scripts/deploy.sh sha-abc1234`. Script tự sao lưu CSDL và tệp đính kèm trước khi chạy migration.
- **Rollback:** xem các bản đã chạy trong `deploy_history.log`, chạy lại `deploy.sh` với tag trước đó. Khi health check thất bại, script in sẵn lệnh rollback.
- **Bản đang chạy:** `grep APP_IMAGE .env` hoặc `dc ps`.

Rollback chỉ đổi code. Nếu bản lỗi đã chạy migration thay đổi cấu trúc bảng, phải khôi phục backup (mục 5) hoặc viết migration sửa. Vì vậy migration xoá cột làm hai lần deploy: lần 1 bỏ mọi chỗ code dùng cột, lần 2 mới xoá cột.

## 3. Xem log

```bash
dc ps
dc logs -f web worker
dc logs --since 30m web | grep '"level": "ERROR"'
sudo tail -f /var/log/nginx/ticketdesk.error.log
```

## 4. Sự cố thường gặp

| Hiện tượng | Kiểm tra | Xử lý |
|---|---|---|
| Site lỗi 500 sau deploy | Sentry, `dc logs --tail 100 web` | Rollback về tag trước, điều tra sau, báo team |
| `/healthz/` trả 503, `"redis": "error"` | `dc ps redis`, `dc logs redis` | `dc restart redis`; web vẫn chạy được vì cache tự bỏ qua khi Redis lỗi, nhưng email/xuất Excel chờ tới khi Redis sống lại |
| `/healthz/` trả 503, `"database": "error"` | `dc ps db`, `df -h` | `dc restart db`; nếu hết ổ đĩa xem dòng dưới |
| 502 Bad Gateway | `dc ps web`, `curl -I http://127.0.0.1:8000/healthz/` | `dc up -d web`; web không lên thì xem log, rollback |
| Hết ổ đĩa | `df -h`, `docker system df`, `du -sh /srv/backup` | `docker image prune -a` (xoá image không dùng), xoá bớt backup cũ đã có bản sao ở máy cá nhân |
| Migration lỗi khi deploy | Log job deploy hoặc output `deploy.sh` | Script dừng trước khi đổi bản đang chạy nên site vẫn chạy bản cũ; sửa migration rồi deploy lại |
| Email không gửi | `dc logs worker | grep notify` | Kiểm tra cấu hình SMTP trong `.env` (`COMPOSE_EMAIL_HOST` phải là SMTP thật, không phải `mailpit`), `dc restart worker` |
| Người dùng báo bị khoá đăng nhập | Lỗi 429 hoặc thông báo “sai quá nhiều lần” | Tự hết sau 5 phút (web) hoặc 1 phút (API). Mở ngay: `dc exec web python manage.py shell -c "from django.core.cache import cache; cache.clear()"` |
| Chứng chỉ HTTPS sắp hết hạn | `sudo certbot certificates` | `sudo certbot renew` |

## 5. Sao lưu và khôi phục

- **Tự động:** cron lúc 2 giờ sáng chạy `scripts/backup.sh`, lưu `ticketdesk_<ngày>.dump` (CSDL) và `media_<ngày>.tar.gz` (tệp đính kèm) ở `/srv/backup`, giữ 14 ngày. Log ở `/srv/backup/backup.log`. Tệp Excel xuất báo cáo được Celery beat tự xoá sau 24 giờ (3 giờ sáng), tệp đính kèm bị xoá thì tệp trên ổ đĩa cũng bị xoá theo.
- **Bằng tay trước thao tác rủi ro:** `bash scripts/backup.sh`.
- **Bản sao ngoài VPS:** chép về máy cá nhân bằng `scp` ít nhất mỗi tuần một lần và trước mỗi lần diễn tập.
- **Khôi phục:**

```bash
bash scripts/restore.sh /srv/backup/ticketdesk_2026-12-17_0200.dump /srv/backup/media_2026-12-17_0200.tar.gz
```

Script hỏi xác nhận (gõ `khoi phuc`), dừng web/worker/beat, khôi phục CSDL (`pg_restore --clean`), tệp đính kèm, khởi động lại và kiểm tra `/healthz/`, in thời gian khôi phục. Mục tiêu: khôi phục xong trong 1 giờ.

### Nhật ký diễn tập

| Ngày | Môi trường | Các bước | Kết quả |
|---|---|---|---|
| 08/12/2026 | Máy dev (compose + `docker-compose.prod.yml`) | Tạo dữ liệu mẫu → backup → xoá toàn bộ ticket, sửa tệp đính kèm → restore | Dữ liệu và tệp trở lại như cũ, 19 giây |
| 21/12/2026 | Production (VPS CloudFly, https://ticketdesk-long.duckdns.org) | Tạo 3 ticket → `backup.sh` → xóa sạch về 0 ticket → `restore.sh` | Đủ lại 3 ticket và media, 37 giây |
