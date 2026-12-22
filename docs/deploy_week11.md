# Tuần 11 — Deploy và vận hành

Tài liệu mô tả cách đưa TicketDesk lên VPS có tên miền và HTTPS, tự deploy khi merge `main`, giám sát lỗi và sao lưu. Lý do chọn cách làm: [ADR-008](adr/ADR-008-deploy-vps.md). Vận hành hằng ngày và xử lý sự cố: [runbook.md](runbook.md).

## 1. Kiến trúc

```
Người dùng ──HTTPS 443──> Nginx (host, Let's Encrypt)
                             │ http://127.0.0.1:8000
                             ▼
                 Docker Compose trên VPS
   web (gunicorn) · worker (Celery) · beat (Celery beat)
   db (PostgreSQL 16) · redis · mailpit      ← không mở cổng ra ngoài
                             │
               Sentry (lỗi)  ·  UptimeRobot (gọi /healthz/ mỗi 5 phút)
```

| File | Vai trò |
|---|---|
| `docker-compose.prod.yml` | Ghi đè cho production: bỏ cổng db/redis/mailpit, web chỉ nghe `127.0.0.1`, giới hạn log 10 MB × 5 file |
| `deploy/nginx/ticketdesk.conf` | Reverse proxy, giới hạn upload 30 MB, chặn `/media/` |
| `deploy/env.production.example` | Mẫu `.env` trên VPS (HTTPS bật, log JSON) |
| `scripts/deploy.sh` | Deploy một tag image: sao lưu trước (khi đã có bản đang chạy), migration, khởi động lại, kiểm tra `/healthz/` |
| `scripts/backup.sh`, `scripts/restore.sh` | Sao lưu và khôi phục CSDL + tệp đính kèm |
| `config/sentry.py` | Bật Sentry cho Django và Celery khi có `SENTRY_DSN` |

## 2. Chuẩn bị VPS (một lần)

VPS Ubuntu 24.04/26.04 LTS, tối thiểu 1 vCPU / 2 GB RAM. Đăng nhập lần đầu bằng root:

```bash
adduser deploy
usermod -aG sudo deploy
rsync --archive --chown=deploy:deploy ~/.ssh /home/deploy
```

Mở cửa sổ terminal mới, kiểm tra `ssh deploy@<IP>` vào được rồi mới sửa `/etc/ssh/sshd_config`:

```
PermitRootLogin no
PasswordAuthentication no
```

```bash
sudo systemctl restart ssh
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw enable
```

Cài Docker (theo hướng dẫn chính thức docs.docker.com/engine/install/ubuntu), sau đó:

```bash
sudo usermod -aG docker deploy
sudo mkdir -p /srv/ticketdesk/scripts /srv/backup
sudo chown -R deploy:deploy /srv/ticketdesk /srv/backup
sudo apt install -y nginx certbot python3-certbot-nginx
```

Đăng xuất rồi đăng nhập lại để nhóm `docker` có hiệu lực.

## 3. Tên miền và HTTPS

1. Tạo subdomain miễn phí trên DuckDNS, trỏ về IP của VPS; kiểm tra `nslookup <tên>.duckdns.org`.
2. Chép `deploy/nginx/ticketdesk.conf` lên `/etc/nginx/sites-available/ticketdesk`, đổi `server_name`:

```bash
sudo ln -s /etc/nginx/sites-available/ticketdesk /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d <tên>.duckdns.org
```

Certbot tự thêm khối `listen 443 ssl`, chuyển hướng http → https và tự gia hạn (`systemctl list-timers | grep certbot`).

## 4. Cấu hình ứng dụng

Chép file cấu hình từ máy cá nhân lên VPS (chạy trong thư mục repo; sau này job deploy tự chép compose và script):

```bash
scp docker-compose.yml docker-compose.prod.yml deploy/env.production.example deploy@<IP>:/srv/ticketdesk/
scp scripts/*.sh deploy@<IP>:/srv/ticketdesk/scripts/
```

Trên VPS:

```bash
cd /srv/ticketdesk
cp env.production.example .env
chmod 600 .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Trong `.env`: dán khoá vừa tạo vào `DJANGO_SECRET_KEY`, đặt `DB_PASSWORD` mạnh, thay `ticketdesk.example.com` bằng tên miền thật trong `ALLOWED_HOSTS` và `CSRF_TRUSTED_ORIGINS`, điền `SENTRY_DSN`. Giữ `localhost,127.0.0.1` trong `ALLOWED_HOSTS` vì healthcheck gọi qua địa chỉ này. Giữ `NUM_PROXIES=1` (đứng sau một Nginx) để giới hạn đăng nhập tính đúng IP người dùng.

Email: mẫu đã để sẵn Gmail SMTP (`smtp.gmail.com:587`, TLS). Điền địa chỉ Gmail và App Password 16 ký tự (Google Account → Security → App passwords). Nếu chưa muốn gửi mail thật thì đổi lại `COMPOSE_EMAIL_HOST=mailpit`, `COMPOSE_EMAIL_PORT=1025`, `EMAIL_USE_TLS=False`; khi đó mail chỉ nằm trong Mailpit trên VPS, người dùng không nhận được.

Nếu package trên GHCR để private: `docker login ghcr.io -u <tài khoản GitHub>` với Personal Access Token quyền `read:packages`. Package public thì không cần.

Deploy lần đầu (lấy tag `sha-xxxxxxx` từ trang package trên GHCR):

```bash
bash scripts/deploy.sh sha-xxxxxxx
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec web python manage.py createsuperuser
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec web python manage.py check --deploy
curl -I https://<tên-miền>/healthz/
```

## 5. Tự deploy từ GitHub Actions

1. Trên máy cá nhân tạo khoá riêng cho CI: `ssh-keygen -t ed25519 -f ~/.ssh/ticketdesk_ci -N ""`, thêm nội dung `ticketdesk_ci.pub` vào `/home/deploy/.ssh/authorized_keys` trên VPS.
2. GitHub → Settings → Secrets and variables → Actions → New repository secret, thêm 3 secret: `SSH_HOST` (IP hoặc tên miền), `SSH_USER` (`deploy`), `SSH_KEY` (toàn bộ nội dung file `ticketdesk_ci`).
3. Thêm secret thứ tư bắt buộc `SSH_KNOWN_HOSTS` để CI chỉ tin đúng khoá của VPS: trên máy cá nhân chạy `ssh-keyscan -H <IP>`, so dấu vân tay với `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` trên VPS, khớp thì dán toàn bộ output vào secret. Thiếu `SSH_HOST`/`SSH_USER`/`SSH_KEY` thì job deploy bỏ qua kèm cảnh báo; đã có ba secret đó nhưng thiếu `SSH_KNOWN_HOSTS` thì job thất bại (`exit 1`) để chống giả mạo máy chủ SSH.
4. Merge một PR vào `main`: job `deploy` chạy sau `docker`, chép file compose + `scripts/` lên VPS rồi gọi `deploy.sh sha-<7 ký tự commit>`.

Trước khi migration, `deploy.sh` tự chạy `backup.sh` nếu đã có bản đang chạy (tắt bằng `BACKUP_BEFORE_MIGRATE=0`). Job không huỷ một lần deploy đang chạy; chưa có secret thì bỏ qua kèm cảnh báo, không làm đỏ pipeline.

## 6. Giám sát

| Công cụ | Cấu hình |
|---|---|
| Sentry (gói Developer miễn phí) | Tạo project Django, lấy DSN cho vào `.env`; bật Alert “gửi email khi có issue mới”. Thử: `docker compose ... exec web python manage.py shell -c "import sentry_sdk; sentry_sdk.capture_message('thu sentry')"` |
| UptimeRobot (gói Free) | Monitor HTTP(s) tới `https://<tên-miền>/healthz/`, chu kỳ 5 phút, cảnh báo qua email. `/healthz/` trả 503 khi DB hoặc Redis lỗi nên UptimeRobot báo cả khi web còn sống nhưng phụ thuộc chết |
| Log | `docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f web worker` (log JSON một dòng) |

## 7. Sao lưu

```bash
crontab -e
0 2 * * * /usr/bin/bash /srv/ticketdesk/scripts/backup.sh >> /srv/backup/backup.log 2>&1
```

Kéo bản sao về máy cá nhân (chạy trên máy cá nhân):

```bash
scp deploy@<IP>:/srv/backup/ticketdesk_*.dump deploy@<IP>:/srv/backup/media_*.tar.gz ./ticketdesk-backup/
```

Khôi phục và diễn tập: xem [runbook.md](runbook.md#5-sao-lưu-và-khôi-phục).

## 8. Kiểm tra trước khi bàn giao

| Mục | Lệnh / cách kiểm tra |
|---|---|
| `DEBUG=False`, `SECRET_KEY` từ env | Có sẵn trong `config.settings.prod`; thiếu `DJANGO_SECRET_KEY` thì không khởi động |
| `check --deploy` sạch | `System check identified no issues (1 silenced)` — W021 được tắt có chủ đích (ADR-008) |
| Chỉ mở 22/80/443 | `sudo ufw status`, `sudo ss -tlnp` (5432, 6379 không xuất hiện ở `0.0.0.0`) |
| HTTPS | `curl -I http://<tên-miền>` trả 301 sang https; header `Strict-Transport-Security` có mặt |
| Media không công khai | `curl -I https://<tên-miền>/media/attachments/` trả 404 |
| Giới hạn đăng nhập | Gọi `POST /api/v1/auth/login/` sai 6 lần trong 1 phút, lần thứ 6 trả 429; form đăng nhập web sai 5 lần thì bị khoá 5 phút |

## 9. Kết quả kiểm chứng trên máy và production

- **Trên máy dev (staging bằng `docker-compose.prod.yml`):**
  - `docker compose -f docker-compose.yml -f docker-compose.prod.yml config`: db, redis, mailpit không còn cổng công khai; web chỉ `127.0.0.1:8000`.
  - Diễn tập khôi phục trên thư mục tạm: dữ liệu và tệp trở về như cũ trong 19 giây.
  - `shellcheck` sạch cho 3 script; `actionlint` sạch cho `ci.yml`; `check --deploy` với settings prod sạch.
- **Trên VPS production (21/12/2026 — CloudFly Standard, Ubuntu 26.04.1 LTS, https://ticketdesk-long.duckdns.org):**
  - Đã bật user `deploy`, khoá SSH Ed25519, `PermitRootLogin no`, `PasswordAuthentication no`, UFW chỉ mở `22/80/443`, `ss -tlnp` không mở `5432`/`6379`.
  - Certbot cấp chứng chỉ ECDSA Let's Encrypt (hạn 89 ngày tới 21/03/2027); `manage.py check --deploy` đạt `no issues (1 silenced)`.
  - GitHub Actions tự deploy thành công ngay lần đầu qua PR #21/#22 (commit `d9dc093`, 4/4 job xanh: Lint 21s, Test PostgreSQL 57s, GHCR 59s, Deploy lên VPS 1m42s).
  - Sentry (`TICKETDESK-1`, release `sha-d9dc093`) và UptimeRobot (`Up 100%`, `HEAD/GET /healthz/` trả `200 OK`) hoạt động ổn định; thử đăng nhập sai API lần 6 trả `429`.
  - Diễn tập thực tế: tạo 3 ticket → `backup.sh` → xóa sạch về 0 → `restore.sh` → trở lại đủ 3 ticket trong **37 giây**; đã kéo bản sao lưu ngoài VPS về máy cá nhân.
