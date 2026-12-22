# Tuần 12 — Kịch bản demo trực tiếp và tóm tắt kiến trúc

Tài liệu phục vụ buổi bảo vệ đồ án **TicketDesk** (30 phút: 10 phút demo trực tiếp trên production, 5 phút trình bày kiến trúc & ADR, 10 phút hỏi đáp kỹ thuật, 5 phút tự đánh giá).

---

## 1. Chuẩn bị trước buổi bảo vệ (5–10 phút trước giờ G)

### 1.1. Các tab trình duyệt cần mở sẵn
1. **Production Web (tab chính):** `https://ticketdesk-long.duckdns.org` (đăng nhập sẵn Quản lý; mở thêm 1 cửa sổ ẩn danh để đăng nhập Khách hàng / Nhân viên hỗ trợ cho nhanh).
2. **Tài liệu REST API (Swagger UI):** `https://ticketdesk-long.duckdns.org/api/docs/`
3. **GitHub Actions (CI/CD 4/4 job xanh):** `https://github.com/MaiQuoclong/ticketdesk/actions`
4. **Sentry (giám sát lỗi):** `https://rainscales.sentry.io` (project `ticketdesk`, hiển thị release `sha-<commit>`)
5. **UptimeRobot (giám sát sống 100%):** `https://dashboard.uptimerobot.com`
6. **Gmail (hộp thư nhận email thông báo thật):** mở sẵn tài khoản Gmail dùng để nhận thông báo ticket.

### 1.2. Tài khoản & mật khẩu trong dự án

#### A. Môi trường phát triển local (sau khi chạy `python manage.py seed_demo`)
| Tài khoản | Mật khẩu | Vai trò | Ghi chú |
|---|---|---|---|
| `admin` | `admin123` | Quản trị viên (Superuser) | Toàn quyền Web, API và `/admin/` |
| `quanly01` | `matkhau123` | Quản lý (`manager`) | Dashboard, gán việc, quản lý user/danh mục, xuất Excel |
| `agent01`, `agent02` | `matkhau123` | Nhân viên hỗ trợ (`agent`) | Xem danh sách, xử lý ticket, ghi chú nội bộ |
| `khachhang01`, `khachhang02` | `matkhau123` | Khách hàng (`customer`) | Chỉ xem, tạo, bình luận công khai trên ticket của mình |

#### B. Môi trường Production (`https://ticketdesk-long.duckdns.org`)
> **Lưu ý bảo mật:** Không lưu mật khẩu thật của production trong kho mã nguồn công khai; mật khẩu thật được lưu riêng trong ghi chú cá nhân của sinh viên.

| Tài khoản | Vai trò | Mật khẩu |
|---|---|---|
| `maiquoclong` | Quản trị viên (Superuser / Quản lý) | *(đặt khi chạy `createsuperuser` / `changepassword`)* |
| `demo_quanly` | Quản lý (`manager`) | *(tạo bằng lệnh chuẩn bị dữ liệu bên dưới)* |
| `demo_nhanvien` | Nhân viên hỗ trợ (`agent`) | *(tạo bằng lệnh chuẩn bị dữ liệu bên dưới)* |
| `demo_khach` | Khách hàng (`customer`) | *(tạo bằng lệnh chuẩn bị dữ liệu bên dưới)* |

### 1.3. Lệnh terminal cần chuẩn bị

#### Trên máy Windows (PowerShell / VS Code) — kiểm tra nhanh trước giờ demo
```powershell
curl.exe -I https://ticketdesk-long.duckdns.org/healthz/
ssh ticketdesk
```

#### Trên VPS (`/srv/ticketdesk`) — kiểm tra container, chứng chỉ và xem log trực tiếp
```bash
cd /srv/ticketdesk
alias dc='docker compose -f docker-compose.yml -f docker-compose.prod.yml'
dc ps
dc exec web python manage.py check --deploy
sudo ufw status
dc logs -f --tail 30 web worker
```

#### Tạo nhanh 3 tài khoản & dữ liệu demo sạch trên VPS (chạy 1 lần trước buổi bảo vệ, thay mật khẩu mạnh trước khi chạy)
```bash
cd /srv/ticketdesk
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec web python manage.py shell -c "
from apps.accounts.models import User
from apps.tickets.models import Category, Ticket

for name in ('Phần mềm', 'Phần cứng', 'Mạng'):
    Category.objects.get_or_create(name=name)

specs = [
    ('demo_quanly', 'quanly@example.com', User.Role.MANAGER, True, 'THAY_MAT_KHAU_MANH_1'),
    ('demo_nhanvien', 'nhanvien@example.com', User.Role.AGENT, False, 'THAY_MAT_KHAU_MANH_2'),
    ('demo_khach', 'khach@example.com', User.Role.CUSTOMER, False, 'THAY_MAT_KHAU_MANH_3'),
]
for username, email, role, is_staff, pwd in specs:
    u, _ = User.objects.get_or_create(username=username, defaults={'email': email, 'role': role, 'is_staff': is_staff})
    u.role = role
    u.is_staff = is_staff
    u.set_password(pwd)
    u.save()
print('Da chuan bi xong 3 tai khoan demo!')
"
```

#### Chạy dự phòng ở local (chỉ dùng nếu mất mạng hội trường)
```powershell
cd e:\Rainscales\TicKetDesk\ticketdesk
docker compose up -d
# Mở http://127.0.0.1:8000 (hoặc http://127.0.0.1:8025 để xem email Mailpit)
```

---

## 2. Kịch bản demo trực tiếp trên production (10 phút)

| Thời gian | Vai trò / Tab | Thao tác trực tiếp | Điểm cần nhấn mạnh cho hội đồng |
|---|---|---|---|
| **0:00 – 1:30** | **Tổng quan HTTPS & sức khỏe hệ thống** (Tab Production + Terminal) | Mở `https://ticketdesk-long.duckdns.org` (chỉ ổ khoá HTTPS), chạy nhanh `curl -I https://ticketdesk-long.duckdns.org/healthz/` trên terminal | Chạy thật trên VPS Ubuntu 26.04 + Nginx + Let's Encrypt; header HSTS/X-Frame-Options/nosniff; gợi ý mật khẩu mẫu tự ẩn khi `DEBUG=False`. |
| **1:30 – 3:30** | **Khách hàng (`demo_khach`)** (Cửa sổ ẩn danh) | Đăng nhập → bấm **Tạo yêu cầu** (chọn danh mục, mức Cao, đính kèm 1 ảnh `.png`) → thử tải tệp giả/sai định dạng bị từ chối → quay lại danh sách thấy chỉ có ticket của mình | Kiểm tra tệp đính kèm theo chữ ký đầu tệp & giới hạn 5 tệp/ticket; cách ly dữ liệu khách hàng ở tầng `get_queryset` (chống IDOR). |
| **3:30 – 5:30** | **Quản lý (`maiquoclong` / `demo_quanly`)** (Tab chính + Gmail) | Mở danh sách ticket → gán ticket vừa tạo cho `demo_nhanvien` bằng HTMX (không tải lại trang) → mở lịch sử thay đổi (`TicketHistory`) → mở tab **Gmail** cho thấy email thông báo thật vừa tới | Cập nhật tức thì với HTMX; logic nghiệp vụ tập trung ở `services.py` (`transaction.atomic` + `select_for_update`); gửi mail chạy nền qua Celery + Redis sau `transaction.on_commit`. |
| **5:30 – 7:00** | **Nhân viên hỗ trợ (`demo_nhanvien`)** | Đăng nhập → lọc/tìm kiếm động bằng HTMX → viết 1 **ghi chú nội bộ** và 1 bình luận công khai → chuyển trạng thái sang **Đã xử lý** (`RESOLVED`) → quay lại cửa sổ Khách hàng chứng minh khách không thấy ghi chú nội bộ | Phân tách rõ ghi chú nội bộ và bình luận công khai; Agent không đóng/xoá ticket hay vào `/manage/`. |
| **7:00 – 8:30** | **Dashboard, SLA & Xuất Excel** (Quản lý) | Mở **Dashboard**: xem thẻ tổng quan, biểu đồ Chart.js, danh sách quá hạn SLA 24h → bấm **Xuất Excel** chạy nền và tải tệp `.xlsx` về mở | Truy vấn thống kê tối ưu (`annotate`/`aggregate`), cache Redis (xoá cache khi dữ liệu đổi), xuất Excel nền bằng `openpyxl` có chống Excel Formula Injection. |
| **8:30 – 10:00** | **REST API & Vận hành** (Swagger + Actions + Sentry + UptimeRobot) | Mở `/api/docs/` → gọi thử `POST /api/v1/auth/login/` lấy JWT và `GET /api/v1/tickets/` → lướt nhanh 3 tab: **GitHub Actions** (4/4 job xanh có `Deploy lên VPS`), **Sentry** (`sha-<commit>`), **UptimeRobot** (`Up 100%`) | 32 thao tác API trên 21 đường dẫn; CI/CD tự test 474 test (độ phủ 97%) và tự deploy lên VPS khi merge `main`; sao lưu tự động 02:00 và diễn tập khôi phục 37 giây. |

---

## 3. Tóm tắt kiến trúc hệ thống (5 phút)

### 3.1. Luồng xử lý một yêu cầu trên production
```text
Trình duyệt / Mobile / API Client
        │ HTTPS (cổng 443, Let's Encrypt ECDSA)
        ▼
Nginx Reverse Proxy (VPS host: server_tokens off, upload ≤ 30 MB, chặn /media/ 404)
        │ HTTP nội bộ (127.0.0.1:8000)
        ▼
Gunicorn + Django 5.2 (ActiveUserMiddleware, RejectNullByteMiddleware, WhiteNoise)
        ├── Web Views + HTMX 2 + Bootstrap 5.3 + Chart.js 4
        ├── REST API (DRF + SimpleJWT + drf-spectacular Swagger)
        └── Tầng nghiệp vụ (apps/tickets/services.py: atomic, select_for_update)
                ├── PostgreSQL 16 (dữ liệu chính, không mở cổng ra ngoài)
                └── Redis 7 (Cache Dashboard + Celery Broker)
                        └── Celery Worker & Beat
                                ├── Gmail SMTP (email thông báo & nhắc quá hạn 08:00)
                                ├── Xuất báo cáo Excel nền (openpyxl, tự dọn sau 24h)
                                └── Webhook ký HMAC-SHA256 (chặn SSRF khi DEBUG=False)
        │
        ├── Sentry (giám sát lỗi Django & Celery theo release sha-<commit>)
        ├── UptimeRobot (gọi HEAD/GET /healthz/ mỗi 5 phút)
        └── Cron 02:00 (scripts/backup.sh → pg_dump + media, giữ 14 ngày + bản sao ngoài VPS)
```

### 3.2. Cấu trúc mô-đun chính
- `config/`: cấu hình tách theo môi trường (`base.py`, `dev.py`, `test.py`, `prod.py`), `celery.py`, `health.py` (`/healthz/`), `sentry.py`, `middleware.py`, `api_exceptions.py`.
- `apps/accounts/`: custom `User` (3 vai trò `customer`, `agent`, `manager`, thuộc tính `is_manager`), `RefreshToken` thu hồi khi đăng xuất/đổi mật khẩu/khóa tài khoản/đổi vai trò, giới hạn đăng nhập sai theo IP + username.
- `apps/tickets/`: 5 model (`Category`, `Ticket`, `Comment`, `Attachment`, `TicketHistory`), tầng `services.py`, `selectors.py`, `reports.py`, `validators.py`, `tasks.py`, Web/HTMX `views.py`, REST API `api/`, Django Admin (`django-unfold`), 474 kiểm thử tự động.
- `deploy/` & `scripts/`: `docker-compose.prod.yml`, `deploy/nginx/ticketdesk.conf`, `deploy/env.production.example`, `scripts/deploy.sh`, `scripts/backup.sh`, `scripts/restore.sh`.

### 3.3. Tám quyết định kiến trúc (ADR-001 → ADR-008)
| ADR | Quyết định | Lý do chính |
|---|---|---|
| **ADR-001** | Chọn PostgreSQL 16 + custom `User` + tầng `services.py` | Tối ưu truy vấn, `select_for_update`, tách nghiệp vụ dùng chung cho Web/API/Celery |
| **ADR-002** | Xác thực API bằng JWT (`SimpleJWT`) + bảng `RefreshToken` | Access token ngắn hạn (15 phút), xoay vòng và thu hồi được refresh token khi đăng xuất/đổi mật khẩu/khóa tài khoản |
| **ADR-003** | Dùng `pytest-django` + `factory_boy` | Test độc lập, dễ đọc theo mẫu AAA, không phụ thuộc fixture JSON cứng |
| **ADR-004** | Giao diện Django Template + HTMX 2 thay cho SPA | Tương tác không tải lại trang, giữ trọng tâm backend, triển khai gọn |
| **ADR-005** | Webhook gửi nền qua Celery và ký `HMAC-SHA256` | Không chặn request chính, chống giả mạo payload, tự thử lại khi lỗi mạng |
| **ADR-006** | Dùng Celery + Redis cho tác vụ nền & cache Dashboard | Tách việc nặng (email, xuất Excel, nhắc quá hạn) khỏi luồng HTTP |
| **ADR-007** | Đóng gói Docker 3 stage (`uv`) + đẩy image lên GHCR | Image gọn (~369 MB), chạy user thường không root, gắn tag theo commit SHA |
| **ADR-008** | Deploy trên 1 VPS + Nginx/Certbot, tắt `SECURE_HSTS_PRELOAD` | Phù hợp ngân sách dự án cá nhân; dùng subdomain `duckdns.org` nên tắt cảnh báo `W021` có chủ đích và bù bằng sao lưu ngoài VPS |

---

## 4. Tóm tắt tự đánh giá (5 phút cuối)

- **Đã đạt được:** Hoàn thiện đầy đủ vòng đời sản phẩm trong 12 tuần; chạy thật trên HTTPS tại `https://ticketdesk-long.duckdns.org` (kiểm thử tốt trên cả máy tính và điện thoại Android thật); 474 kiểm thử tự động (độ phủ 97%); CI/CD tự kiểm tra và tự deploy lên VPS khi merge `main`; giám sát Sentry + UptimeRobot 100%; diễn tập sao lưu/khôi phục thực tế thành công trong **37 giây**.
- **Hạn chế chấp nhận & hướng mở rộng:** (1) Chưa tách riêng máy chủ Staging độc lập (dùng `docker-compose.prod.yml` trên máy cá nhân để thử trước khi đẩy lên VPS); (2) Chạy tập trung trên 1 VPS duy nhất và tắt `SECURE_HSTS_PRELOAD` do dùng tên miền phụ `duckdns.org`. Khi mở rộng thực tế có thể mua tên miền riêng, tách PostgreSQL/Redis ra dịch vụ độc lập và chuyển lưu trữ tệp đính kèm sang S3-compatible (`django-storages`).
