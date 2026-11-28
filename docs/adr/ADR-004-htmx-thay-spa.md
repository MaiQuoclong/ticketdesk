# ADR-004: Dùng Django Template + HTMX thay vì SPA (React/Vue)

- **Ngày:** 26/11/2026
- **Trạng thái:** Đã chấp nhận

## Bối cảnh
Tuần 9 cần làm giao diện web cho 5 màn hình (đăng nhập, danh sách, tạo, chi tiết, dashboard). Nhiều thao tác cần cập nhật một phần trang mà không tải lại: đổi trạng thái, gán người xử lý, bình luận, lọc danh sách. Backend đã có sẵn view Django, form, phân quyền theo vai trò và REST API. Dự án do một người làm trong thời gian ngắn.

## Các phương án đã cân nhắc
- **SPA bằng React hoặc Vue gọi REST API:** giao diện linh hoạt nhưng phải dựng thêm một dự án frontend (Node, bundler, router), xử lý JWT ở trình duyệt, lặp lại phân quyền và kiểm tra form ở hai nơi.
- **Django Template thuần, mỗi thao tác tải lại trang:** đơn giản nhất nhưng trải nghiệm chậm, mất vị trí cuộn và trạng thái bộ lọc.
- **Django Template + HTMX (chọn):** server vẫn render HTML, HTMX chỉ thay phần trang cần đổi.

## Quyết định
Dùng Django Template + Bootstrap 5.3 + HTMX 2 (tải từ CDN). Mỗi thao tác trả về partial HTML trong `templates/tickets/partials/`; khi một thao tác làm đổi nhiều vùng thì dùng `hx-swap-oob`. Chart.js chỉ dùng riêng cho biểu đồ dashboard.

## Hệ quả
- **(+)** Phân quyền, form và kiểm tra dữ liệu chỉ viết một lần ở server; test bằng client Django như view thường.
- **(+)** Không cần Node hay bước build frontend; Docker image chỉ cần Python.
- **(−)** Giao diện phức tạp kiểu kéo thả nhiều bước sẽ khó làm hơn SPA.
- **(−)** Phụ thuộc CDN cho HTMX và Chart.js; nếu cần chạy không có Internet phải chép về `static/`.
