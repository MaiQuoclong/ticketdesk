# Tuần 10 — Docker và CI/CD

Tài liệu mô tả cách TicketDesk được đóng gói bằng Docker, chạy toàn hệ thống bằng Docker Compose, kiểm tra tự động bằng GitHub Actions và đẩy image lên GitHub Container Registry (GHCR). Lý do chọn cách làm: [ADR-007](adr/ADR-007-docker-ghcr.md).

## 1. Chạy nhanh

```bash
git clone https://github.com/MaiQuoclong/ticketdesk.git
cd ticketdesk
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py seed_demo
```

Mở http://localhost:8000 (tài khoản demo trong README), hộp thư thử ở http://localhost:8025.

Dừng: `docker compose down` (giữ dữ liệu) hoặc `docker compose down -v` (xoá cả dữ liệu).

## 2. Chuẩn bị cho production trong code

| Thành phần | Nội dung |
|---|---|
| `gunicorn` | Máy chủ WSGI trong container, 3 worker, log truy cập ra stdout |
| `whitenoise` | Phục vụ file tĩnh ngay trong Django, file được nén gzip và gắn mã hash (`CompressedManifestStaticFilesStorage`); chỉ bật ở `config.settings.prod` |
| `config/settings/prod.py` | `DEBUG=False`; `DJANGO_SECRET_KEY` bắt buộc (thiếu thì dừng ngay); chuyển hướng HTTPS, HSTS, cookie secure, `CSRF_TRUSTED_ORIGINS` đọc từ biến môi trường, mặc định là chế độ an toàn |
| `/healthz/` | Kiểm tra cơ sở dữ liệu (`SELECT 1`) và Redis (ping, timeout 1 s); trả `200` hoặc `503`, không cần đăng nhập, không lộ chi tiết lỗi; được miễn chuyển hướng HTTPS để healthcheck nội bộ gọi qua http |
| `tzdata` | Dữ liệu múi giờ đi kèm thư viện, không phụ thuộc hệ điều hành (xem mục 8) |

## 3. Dockerfile

Ba stage, đều dựa trên `python:3.12-slim`:

| Stage | Việc làm |
|---|---|
| `base` | Đặt `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`, thư mục `/app` |
| `builder` | Chép `uv` 0.13.0 từ image chính thức, chép `pyproject.toml` + `uv.lock`, chạy `uv sync --frozen --no-dev --no-install-project` (có cache mount, biên dịch sẵn bytecode) |
| `runtime` | Tạo user `app` (uid 1000), chép `.venv` từ builder và mã nguồn, chạy `collectstatic` với secret giả chỉ dùng lúc build, chuyển sang `USER app`, mở cổng 8000, `HEALTHCHECK` gọi `/healthz/`, lệnh mặc định là gunicorn |

`.dockerignore` loại `.env`, `.git`, `.venv`, `media`, `staticfiles`, cache, `docs`, toàn bộ test và cấu hình pre-commit, nên image không chứa secret, pytest, ruff hay mypy.

Kích thước image: **khoảng 361 MB**.

## 4. Docker Compose

| Service | Image | Vai trò | Healthcheck / thứ tự chạy |
|---|---|---|---|
| `db` | `postgres:16-alpine` | Cơ sở dữ liệu, volume `pgdata` | `pg_isready` |
| `redis` | `redis:7-alpine` | Broker Celery + cache, volume `redisdata` | `redis-cli ping` |
| `mailpit` | `axllent/mailpit` | Hộp thư thử, giao diện cổng 8025 | — |
| `migrate` | image TicketDesk | Chạy `migrate` một lần rồi thoát | đợi `db` healthy |
| `web` | image TicketDesk | gunicorn, cổng `${WEB_PORT:-8000}` | gọi `/healthz/`; đợi `migrate` xong và `redis` healthy |
| `worker` | image TicketDesk | `celery worker` | `celery inspect ping`; đợi như `web` |
| `beat` | image TicketDesk | `celery beat`, file lịch ở `/tmp` | tắt healthcheck kế thừa từ Dockerfile |

`web` và `worker` dùng chung volume `media`, nên file Excel do worker tạo thì web tải về được.

Vẫn chạy dev theo cách cũ được: `docker compose up -d --wait db redis mailpit` rồi `uv run python manage.py runserver`.

## 5. Biến môi trường

Mẫu đầy đủ ở `.env.example`, chia làm hai phần: chạy dev trên máy (localhost) và chạy bằng compose. Khi chạy bằng compose, `DJANGO_SETTINGS_MODULE`, `DATABASE_URL`, `REDIS_URL`, `CACHE_URL` và Celery được compose tự đặt (host `db`, `redis`, `mailpit`).

| Biến | Mặc định trong compose | Ghi chú |
|---|---|---|
| `DJANGO_SECRET_KEY` | lấy từ `.env` | Bắt buộc; để trống thì web dừng với lỗi `SECRET_KEY must not be empty` |
| `DB_PASSWORD` | `ticketdesk` | Dùng cho cả PostgreSQL và `DATABASE_URL` |
| `WEB_PORT` | `8000` | Cổng máy chủ của `web` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | |
| `CSRF_TRUSTED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | |
| `SECURE_SSL_REDIRECT` | `False` | Bật `True` khi có HTTPS |
| `SECURE_HSTS_SECONDS` | `0` | Đặt `31536000` khi có HTTPS |
| `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` | `False` | Bật `True` khi có HTTPS |
| `COMPOSE_EMAIL_HOST`, `COMPOSE_EMAIL_PORT` | `mailpit`, `1025` | Đổi sang `smtp.gmail.com`, `587` để gửi thật |
| `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | lấy từ `.env` | |
| `WEBHOOK_URL`, `WEBHOOK_SECRET`, `WEBHOOK_TIMEOUT` | trống, trống, `5` | |
| `LOG_LEVEL`, `LOG_FORMAT` | `INFO`, `keyvalue` | |

Các giá trị HTTPS mặc định tắt chỉ để chạy thử trên máy qua http. Khi deploy thật phải đổi `DJANGO_SECRET_KEY`, `DB_PASSWORD` và bật lại HTTPS; khi đó `manage.py check --deploy` trong container chỉ còn cảnh báo W021 (HSTS preload, cố ý chưa bật).

## 6. CI/CD với GitHub Actions

File `.github/workflows/ci.yml`, chạy khi mở hoặc cập nhật pull request, khi push lên `main`/`develop` và khi push tag `v*`. Lần chạy cũ của cùng nhánh bị huỷ khi có lần chạy mới.

| Job | Chạy khi | Các bước |
|---|---|---|
| `lint` | mọi lần | uv 0.13.0 + Python 3.12 (có cache), `uv sync --frozen`, Ruff check + format (bản mới và 0.6.9 giống pre-commit), mypy |
| `test` | mọi lần | Service PostgreSQL 16 + Redis 7 có healthcheck; `manage.py check`, `makemigrations --check --dry-run`, `pytest --create-db --cov=apps` (dưới 70% là fail), lưu `coverage.xml` |
| `docker` | chỉ khi push, sau khi `lint` và `test` xanh | Đăng nhập GHCR bằng `GITHUB_TOKEN`, tạo tag bằng `docker/metadata-action`, build + push bằng `docker/build-push-action` có cache `type=gha` |

Tag của image `ghcr.io/maiquoclong/ticketdesk`:

| Tag | Ví dụ | Khi nào |
|---|---|---|
| `sha-<40 ký tự>` và `sha-<7 ký tự>` | `sha-9f968de` | Mọi lần push |
| Tên nhánh | `develop`, `main` | Push lên nhánh |
| Phiên bản | `1.0.0` | Push tag `v1.0.0` |
| `latest` | | Chỉ khi push lên `main` |

Không chỉ dùng `latest` vì `latest` luôn bị ghi đè: không biết server đang chạy commit nào và không quay lại bản trước được. Deploy nên dùng tag SHA.

## 7. Lấy image từ GHCR

```bash
docker pull ghcr.io/maiquoclong/ticketdesk:develop
docker pull ghcr.io/maiquoclong/ticketdesk:sha-<7 ký tự đầu của commit>
```

Nếu package để private thì đăng nhập trước bằng Personal Access Token có quyền `read:packages`:

```bash
echo <token> | docker login ghcr.io -u <tên GitHub> --password-stdin
```

Chạy compose bằng image trên GHCR thay vì build: đặt `APP_IMAGE=ghcr.io/maiquoclong/ticketdesk:<tag>` trong `.env`, rồi:

```bash
docker compose pull migrate web worker beat
docker compose up -d --no-build
```

## 8. Kiểm tra đã làm

| Kiểm tra | Kết quả |
|---|---|
| Container chạy gunicorn, nối db/redis | `healthy`; `/healthz/`, file tĩnh, login, admin trả 200; file tĩnh trả nén gzip |
| `docker compose up -d --build` | 7 service lên; `migrate` kết thúc mã 0; `web`, `worker` healthy |
| Thử như mentor: clone sạch → `cp .env.example .env` → `up --build` → `seed_demo` | 11/11 bước đạt: khách tạo ticket, quản lý gán và xem thống kê, agent bình luận, 2 email về Mailpit qua worker |
| Gửi email thật qua Gmail | `sendtestemail` gửi được từ máy dev và từ trong container |
| Giả lập CI trên `ubuntu:24.04` trắng + PostgreSQL/Redis mới | Lint sạch, 349 test đạt, coverage 98,34% |
| Giả lập đẩy và kéo image | Registry cục bộ nhận đủ 3 tag; kéo về theo tag SHA chạy `healthy` |
| actionlint cho `ci.yml` | Không lỗi |

## 9. Sự cố gặp phải

| Sự cố | Nguyên nhân | Cách xử lý |
|---|---|---|
| Worker và beat trong container crash `No module named 'packaging'` | Kombu cần `packaging` khi dùng Redis nhưng chỉ khai báo trong extra `redis`; máy dev có sẵn nhờ gói dev kéo vào, image `--no-dev` thì không | Đổi dependency thành `celery[redis]` |
| 104 test fail `ZoneInfoNotFoundError: Asia/Ho_Chi_Minh` khi giả lập CI | Máy Linux tối giản không có dữ liệu múi giờ của hệ điều hành | Thêm gói `tzdata` |
| Dùng `${DJANGO_SECRET_KEY:?}` trong compose làm hỏng cả lệnh `docker compose up -d db redis mailpit` khi chưa có `.env` | Compose kiểm tra biến bắt buộc cho toàn file | Đổi sang `${DJANGO_SECRET_KEY:-}`; Django prod vẫn dừng nếu khoá rỗng |
| WhiteNoise cảnh báo thiếu thư mục `staticfiles/` khi chạy dev và test | Middleware đặt ở settings chung | Chỉ chèn middleware ở `config.settings.prod` |
| `beat` bị đánh dấu unhealthy | Kế thừa `HEALTHCHECK` gọi `/healthz/` từ Dockerfile nhưng beat không chạy web | Tắt healthcheck cho `beat` và `migrate`, `worker` dùng `celery inspect ping` |
| Giả lập CI có 15 cảnh báo `InsecureKeyLengthWarning` ở các test JWT | Khoá giả `DJANGO_SECRET_KEY` trong `ci.yml` chỉ dài 25 byte, SimpleJWT dùng nó để ký HS256 (khuyến nghị tối thiểu 32 byte) | Đổi khoá giả trong CI thành chuỗi 56 ký tự |
| Gửi Gmail lỗi `SMTPServerDisconnected` | `.env` còn để `EMAIL_HOST_USER` mẫu và `DEFAULT_FROM_EMAIL` thiếu `< >` | Sửa `.env` |

## 10. Bảo vệ nhánh trên GitHub

Sau khi CI chạy lần đầu, vào **Settings → Branches → Add branch ruleset** (hoặc **Add rule**) cho `main` và `develop`:

- Bắt buộc tạo pull request trước khi merge.
- Bắt buộc các status check `Lint (ruff, mypy)` và `Test (PostgreSQL)` đạt.
- Chặn force push và chặn xoá nhánh.
