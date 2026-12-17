# ADR-008: Deploy lên VPS bằng Docker Compose, Nginx trên host, tự deploy từ GitHub Actions

- **Ngày:** 08/12/2026
- **Trạng thái:** Đã chấp nhận

## Bối cảnh
Tuần 11 cần đưa TicketDesk lên máy chủ thật có tên miền và HTTPS, nhận cảnh báo khi có lỗi, deploy tự động khi merge `main`, sao lưu và khôi phục được. Image đã có sẵn trên GHCR (tag theo commit SHA, xem [ADR-007](ADR-007-docker-ghcr.md)). Checklist của mentor: `DEBUG=False`, `ALLOWED_HOSTS` đúng, `SECRET_KEY` từ biến môi trường, `check --deploy` sạch cảnh báo, chỉ mở cổng 22/80/443.

## Các phương án đã cân nhắc
- **PaaS (Railway, Render, Fly.io):** không phải tự quản lý server, nhưng không luyện được bảo mật VPS, Nginx, backup; worker + beat + PostgreSQL + Redis thường phải trả phí.
- **Nginx chạy trong compose:** gom hết vào một file, nhưng Certbot phải chạy kiểu container và tự gia hạn phức tạp hơn.
- **VPS Ubuntu + Docker Compose, Nginx và Certbot cài trên host (chọn),** đúng theo giáo trình.

## Quyết định
- Trên VPS chỉ có thư mục `/srv/ticketdesk` chứa `docker-compose.yml`, `docker-compose.prod.yml`, `.env` và `scripts/`; không clone mã nguồn, chỉ kéo image từ GHCR.
- `docker-compose.prod.yml` bỏ toàn bộ cổng của db, redis, mailpit và chỉ mở web ở `127.0.0.1:8000`. Lý do: cổng Docker publish đi vòng qua `ufw`, nên chặn bằng firewall là không đủ.
- Nginx trên host nhận HTTPS (Let's Encrypt qua `certbot --nginx`), chuyển tiếp tới `127.0.0.1:8000`, gửi `X-Forwarded-Proto` để Django nhận ra HTTPS (`SECURE_PROXY_SSL_HEADER`).
- **Khác giáo trình:** Nginx **không** phục vụ `/media/` (trả 404). Tệp đính kèm chỉ tải qua view có kiểm tra quyền, nếu không ai có đường dẫn cũng tải được tệp của người khác. File tĩnh do WhiteNoise phục vụ trong container, nên Nginx không cần thư mục static. `client_max_body_size 30M` vì một lần tải lên tối đa 5 tệp × 5 MB.
- `scripts/deploy.sh <tag>`: pull image, chạy migration trước, rồi `up -d`, gọi `/healthz/`; lưu tag vào `.env` và `deploy_history.log`. Rollback = chạy lại với tag cũ.
- Job `deploy` trong CI chỉ chạy khi push `main`, sau khi build image xong; SSH bằng 3 repository secret `SSH_HOST`, `SSH_USER`, `SSH_KEY`; không huỷ một lần deploy đang chạy. Chưa có secret thì bỏ qua kèm cảnh báo.
- Sentry gói miễn phí cho cả Django và Celery, chỉ bật khi có `SENTRY_DSN`, `release` là tag image, không gửi thông tin người dùng và nội dung request.
- Backup: `scripts/backup.sh` lúc 2 giờ sáng (cron) gồm `pg_dump -Fc` và nén thư mục media, giữ 14 ngày; bản sao kéo về máy cá nhân bằng `scp`. `scripts/restore.sh` khôi phục cả hai.
- **HSTS preload:** giữ `SECURE_HSTS_PRELOAD=False` và tắt riêng cảnh báo `security.W021` (chỉ khi preload đang tắt). Giáo trình đặt HSTS nhưng không bật preload, trong khi mentor yêu cầu `check --deploy` sạch cảnh báo. Site dùng subdomain miễn phí không thuộc sở hữu của mình; đưa vào danh sách preload của trình duyệt gần như không gỡ được và ảnh hưởng cả tên miền cha. HSTS 1 năm vẫn bật cho các lần truy cập sau lần đầu.
- Staging: không dựng server riêng, dùng `docker compose` trên máy dev với cùng image và `config.settings.prod`.

## Hệ quả
- **(+)** Merge vào `main` là tự deploy; image gắn tag SHA nên biết chính xác bản đang chạy và rollback bằng một lệnh.
- **(+)** Chỉ cổng 22/80/443 ra Internet; db, redis không thể truy cập từ ngoài.
- **(+)** Đã diễn tập backup → xoá dữ liệu → khôi phục trên máy (19 giây với dữ liệu mẫu).
- **(−)** Một VPS duy nhất: VPS hỏng là dừng dịch vụ tới khi dựng lại từ backup.
- **(−)** Không có HSTS preload nên lần truy cập đầu tiên bằng http vẫn đi qua một lần chuyển hướng.
- **(−)** Staging trên máy dev không kiểm tra được Nginx, HTTPS và hạ tầng Ubuntu.
