# ADR-005: Gửi webhook bằng tác vụ nền, ký HMAC-SHA256

- **Ngày:** 26/11/2026
- **Trạng thái:** Đã chấp nhận

## Bối cảnh
Hệ thống khác (chat nội bộ, công cụ giám sát) cần biết khi ticket đổi trạng thái. Máy nhận có thể chậm hoặc tạm lỗi, và không được để người dùng TicketDesk phải chờ. Máy nhận cũng cần biết request đúng là do TicketDesk gửi và không bị sửa giữa đường.

## Các phương án đã cân nhắc
- **Gửi HTTP ngay trong request của người dùng:** đơn giản nhưng người dùng phải chờ, và máy nhận lỗi thì thao tác của người dùng cũng lỗi theo.
- **Để hệ thống khác tự gọi API hỏi định kỳ (polling):** không cần webhook nhưng chậm và tốn request vô ích.
- **Webhook qua Celery, có chữ ký (chọn).**

## Quyết định
- Sau khi transaction lưu thành công (`transaction.on_commit`), đưa task `send_webhook` vào hàng đợi Celery.
- Thân request là JSON gồm `event`, `event_id`, `occurred_at`, thông tin ticket và người thao tác; header `X-TicketDesk-Event`, `X-TicketDesk-Event-Id`.
- Nếu có `WEBHOOK_SECRET` thì ký thân request bằng HMAC-SHA256, gửi trong header `X-TicketDesk-Signature: sha256=<hex>`.
- Lỗi mạng, hết thời gian hoặc máy nhận trả 5xx thì thử lại tối đa 5 lần, giãn cách từ 30 s đến 600 s; lỗi 4xx thì không thử lại.
- Mỗi `event_id` đã gửi thành công được đánh dấu trong cache để không gửi trùng khi task chạy lại.
- Để trống `WEBHOOK_URL` thì tắt webhook.

## Hệ quả
- **(+)** Người dùng không phải chờ; máy nhận tạm lỗi vẫn nhận được sau khi thử lại.
- **(+)** Máy nhận kiểm tra được nguồn gửi bằng secret chung, so sánh chữ ký với `hmac.compare_digest`.
- **(−)** Phụ thuộc worker Celery và Redis; worker dừng thì webhook bị trễ.
- **(−)** Chỉ đảm bảo "ít nhất một lần" trong giới hạn cache; máy nhận nên tự bỏ qua `event_id` đã xử lý.
