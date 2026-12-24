# Đặc tả REST API — Hệ thống TicketDesk (Tuần 3)

## 1. Bảng đặc tả 29 Endpoints

### 1.1 Nhóm Xác thực & Người dùng (`Accounts`)
| Method | Endpoint | Mô tả chức năng | Status Code |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login/` | Đăng nhập bằng username/password, tạo cặp Access Token và lưu bản ghi vào `Refreshtoken` | `200`, `400`, `401`, `429` |
| `POST` | `/api/v1/auth/refresh/` | Gửi refresh token để cấp Access Token mới (kiểm tra `expires_at`, `is_revoked`, tài khoản còn hoạt động; đổi mật khẩu thì mọi refresh token cũ bị thu hồi) | `200`, `400`, `401` |
| `POST` | `/api/v1/auth/logout/` | Đăng xuất, cập nhật `is_revoked = True` cho token tương ứng | `204`, `400`, `401` |
| `GET` | `/api/v1/accounts/me/` | Lấy thông tin cá nhân của tài khoản đang đăng nhập | `200`, `401` |
| `GET` | `/api/v1/accounts/agents/` | Lấy danh sách nhân viên kỹ thuật phục vụ thao tác gán ticket | `200`, `401`, `403` |

### 1.2 Nhóm Danh mục sự cố (`Category`)
| Method | Endpoint | Mô tả chức năng | Status Code |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/categories/` | Lấy danh sách tất cả các danh mục sự cố | `200`, `401` |
| `POST` | `/api/v1/categories/` | Tạo danh mục sự cố mới (trùng tên, kể cả khác hoa/thường, trả `400`) | `201`, `400`, `401`, `403` |
| `PUT` / `PATCH` | `/api/v1/categories/{id}/` | Sửa thông tin danh mục | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/v1/categories/{id}/` | Xóa danh mục (chỉ xóa khi không có ticket nào ràng buộc) | `204`, `401`, `403`, `404`, `409` |

### 1.3 Nhóm Quản lý Yêu cầu (`Ticket`)
| Method | Endpoint | Mô tả chức năng | Status Code |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/tickets/` | Lọc và phân trang danh sách ticket (`Customer` chỉ xem ticket do mình tạo; `Agent` và `Manager` xem toàn bộ) | `200`, `400`, `401`, `404` |
| `POST` | `/api/v1/tickets/` | Tạo yêu cầu hỗ trợ mới | `201`, `400`, `401` |
| `GET` | `/api/v1/tickets/{id}/` | Xem chi tiết thông tin ticket (ticket của người khác trả `404`) | `200`, `401`, `404` |
| `PATCH` | `/api/v1/tickets/{id}/` | Cập nhật thông tin (tiêu đề, mô tả, mức độ ưu tiên) | `200`, `400`, `401`, `404`, `409` |
| `POST` | `/api/v1/tickets/{id}/assign/` | Gán ticket cho kỹ thuật viên xử lý (cập nhật trường `assignee_id`) | `200`, `400`, `401`, `403`, `404`, `409` |
| `POST` | `/api/v1/tickets/{id}/resolve/` | `Agent` hoặc `Manager` chuyển trạng thái ticket sang `RESOLVED` | `200`, `401`, `403`, `404`, `409` |
| `POST` | `/api/v1/tickets/{id}/close/` | Người tạo ticket hoặc `Manager` đóng ticket (`CLOSED`) | `200`, `401`, `403`, `404`, `409` |
| `DELETE` | `/api/v1/tickets/{id}/` | Xóa ticket chưa đóng (chỉ `Manager`) | `204`, `401`, `403`, `404`, `409` |

### 1.4 Nhóm Bình luận, Đính kèm và Lịch sử
| Method | Endpoint | Mô tả chức năng | Status Code |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/tickets/{id}/comments/` | Danh sách bình luận của ticket (`Customer` không thấy ghi chú nội bộ) | `200`, `401`, `404` |
| `POST` | `/api/v1/tickets/{id}/comments/` | Thêm bình luận; `Agent`/`Manager` có thể đánh dấu `is_internal` | `201`, `400`, `401`, `404`, `409` |
| `GET` | `/api/v1/tickets/{id}/attachments/` | Danh sách tệp đính kèm của ticket | `200`, `401`, `404` |
| `POST` | `/api/v1/tickets/{id}/attachments/` | Tải tệp lên (tối đa 5MB, 5 tệp mỗi ticket; `.png`, `.jpg`, `.jpeg`, `.pdf`, `.docx`) | `201`, `400`, `401`, `404`, `409` |
| `DELETE` | `/api/v1/attachments/{id}/` | Xóa tệp đính kèm (người tải lên hoặc `Manager`; ticket đã đóng trả `409`) | `204`, `401`, `403`, `404`, `409` |
| `GET` | `/api/v1/tickets/{id}/history/` | Xem lịch sử thay đổi của ticket (chỉ đọc) | `200`, `401`, `404` |

### 1.5 Nhóm Thống kê, Báo cáo và Tài liệu API
| Method | Endpoint | Mô tả chức năng | Status Code |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/dashboard/summary/` | Thống kê ticket theo trạng thái, theo người xử lý và thời gian xử lý trung bình (`Manager`) | `200`, `401`, `403` |
| `GET` | `/api/v1/dashboard/sla-overdue/` | Danh sách ticket quá SLA 24 giờ chưa `RESOLVED` (tham số `hours` là số nguyên 1–8784 viết bằng chữ số 0–9, sai thì dùng 24) | `200`, `401`, `403` |
| `POST` | `/api/v1/reports/export/` | Tạo tác vụ Celery xuất Excel theo khoảng thời gian, trả về `task_id` (chỉ `Manager`) | `202`, `400`, `401`, `403`, `503` |
| `GET` | `/api/v1/reports/export/{task_id}/` | Kiểm tra trạng thái tác vụ và lấy liên kết tải tệp `.xlsx` | `200`, `401`, `403`, `404` |
| `GET` | `/api/v1/reports/export/{task_id}/download/` | Tải tệp `.xlsx` (chỉ `Manager` đã tạo yêu cầu) | `200`, `401`, `403`, `404` |
| `GET` | `/api/docs/` | Tài liệu Swagger UI sinh tự động từ OpenAPI schema | `200` |

---

## 2. Quy ước chung của API
- **Đặt tên:** Resource là danh từ số nhiều, hành động là HTTP method; hành động nghiệp vụ không khớp CRUD (`assign`, `resolve`, `close`) dùng `POST` tới đường dẫn riêng.
- **Phân trang và lọc:** Danh sách trả về theo trang với tham số `?page=&page_size=` (mặc định 20), kèm `count`, `next`, `previous`; lọc theo `?status=`, `?priority=`, `?assignee=`.
- **Mã lỗi HTTP:**
  - `400 Bad Request`: Dữ liệu đầu vào sai, tệp đính kèm sai định dạng hoặc vượt quá 5MB
  - `401 Unauthorized`: Chưa đăng nhập hoặc token hết hạn
  - `403 Forbidden`: Không đủ quyền thực hiện thao tác
  - `404 Not Found`: Không tìm thấy tài nguyên
  - `409 Conflict`: Xung đột trạng thái nghiệp vụ (ví dụ gán hoặc bình luận vào ticket đã `CLOSED`)
  - `429 Too Many Requests`: Đăng nhập quá 5 lần mỗi phút từ cùng một IP
  - `503 Service Unavailable`: Không đưa được tác vụ xuất báo cáo vào hàng đợi
- **Định dạng lỗi thống nhất:**
```json
{
  "detail": "Ticket đã đóng",
  "code": "ticket_closed"
}
```
