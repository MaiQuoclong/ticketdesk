# Docker

Các tệp Docker của TicketDesk nằm ở thư mục gốc của repo:

| Tệp | Vai trò |
|---|---|
| [`../Dockerfile`](../Dockerfile) | Image ứng dụng nhiều stage (uv → runtime chạy user `app`, gunicorn, WhiteNoise) |
| [`../.dockerignore`](../.dockerignore) | Loại `.env`, `.git`, `.venv`, test, docs khỏi image |
| [`../docker-compose.yml`](../docker-compose.yml) | `db`, `redis`, `mailpit`, `migrate`, `web`, `worker`, `beat` |
| [`../.env.example`](../.env.example) | Mẫu biến môi trường cho chạy dev và chạy bằng compose |

Chạy toàn hệ thống:

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py seed_demo
```

Chỉ chạy dịch vụ phụ trợ để dev bằng `runserver`:

```bash
docker compose up -d --wait db redis mailpit
```

Chi tiết từng stage, service, biến môi trường, CI/CD và GHCR: [docs/docker_cicd_week10.md](../docs/docker_cicd_week10.md).
