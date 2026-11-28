# ADR-007: Đóng gói bằng Docker, chạy CI trên GitHub Actions, lưu image ở GHCR

- **Ngày:** 28/11/2026
- **Trạng thái:** Đã chấp nhận

## Bối cảnh
Tuần 10 cần để mentor hoặc máy chủ chạy được toàn hệ thống (web, worker, beat, PostgreSQL, Redis) bằng ít lệnh nhất, mỗi pull request phải được kiểm tra tự động, và tuần 11 sẽ deploy lên VPS. Mã nguồn đã nằm trên GitHub.

## Các phương án đã cân nhắc
- **Cài trực tiếp lên máy chủ (venv + systemd):** không cần Docker nhưng mỗi máy phải cài Python, thư viện hệ thống, dễ lệch phiên bản giữa dev và server.
- **Docker Hub thay GHCR:** phổ biến nhưng cần thêm tài khoản và token riêng, giới hạn số lần pull ẩn danh.
- **GitLab CI / Jenkins:** mã đang ở GitHub nên phải dựng hoặc nối thêm hệ thống khác.
- **Docker + GitHub Actions + GHCR (chọn).**

## Quyết định
- `Dockerfile` nhiều stage: stage builder dùng uv cài thư viện (không gói dev), stage runtime chỉ chép `.venv` và code, chạy bằng user thường `app`, gom file tĩnh lúc build (WhiteNoise phục vụ), gunicorn 3 worker, có `HEALTHCHECK` gọi `/healthz/`.
- `docker-compose.yml` dùng một image cho `web`, `worker`, `beat`; service `migrate` chạy một lần trước; cấu hình qua biến môi trường (12-factor), mẫu ở `.env.example`.
- GitHub Actions (`.github/workflows/ci.yml`): job lint (Ruff, mypy) và test (PostgreSQL 16 + Redis 7 dạng service) chạy cho mọi PR và push; job docker chỉ chạy khi push và khi lint + test đều xanh.
- Image đẩy lên `ghcr.io/maiquoclong/ticketdesk` bằng `GITHUB_TOKEN`, gắn tag theo commit SHA (đầy đủ và 7 ký tự), tên nhánh, phiên bản khi có tag `v*`; `latest` chỉ cho `main`.

## Hệ quả
- **(+)** Chạy toàn hệ thống bằng `docker compose up -d --build`; đã thử trên bản clone sạch.
- **(+)** Tag theo SHA cho biết chính xác image đang chạy ứng với commit nào và quay lại bản cũ được; không phụ thuộc `latest`.
- **(+)** Không phải quản lý thêm secret cho registry.
- **(−)** Image khoảng 361 MB (Python 3.12 slim + thư viện); build lần đầu chậm, các lần sau nhờ cache.
- **(−)** Trên Windows cần Docker Desktop; gunicorn không chạy được ngoài container trên Windows.
