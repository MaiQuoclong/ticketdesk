# ADR-006: Dùng Celery + Redis cho tác vụ nền và cache

- **Ngày:** 26/11/2026
- **Trạng thái:** Đã chấp nhận

## Bối cảnh
Tuần 8 cần gửi email khi ticket đổi trạng thái hoặc có bình luận, xuất báo cáo Excel có thể vài nghìn dòng, nhắc ticket quá hạn SLA mỗi sáng và cache số liệu thống kê. Các việc này không được làm chậm request của người dùng và phải thử lại được khi máy chủ email tạm lỗi.

## Các phương án đã cân nhắc
- **Làm ngay trong request:** người dùng phải chờ gửi mail và tạo file; SMTP lỗi thì thao tác lỗi theo.
- **Cron + lệnh `manage.py`:** đủ cho việc định kỳ nhưng không xử lý được việc phát sinh theo từng thao tác, không có thử lại.
- **Django-RQ / Dramatiq:** nhẹ hơn nhưng ít tài liệu tiếng Việt, giáo trình dùng Celery.
- **Celery + Redis (chọn).**

## Quyết định
- Celery với Redis làm broker và result backend; Celery Beat chạy lịch định kỳ (`remind_overdue_tickets` lúc 8:00 mỗi ngày).
- Task gửi email tự thử lại khi lỗi SMTP/mạng, giãn cách 30–600 s; task được đưa vào hàng đợi sau khi transaction lưu xong.
- Redis đồng thời làm cache của Django (database 1), lưu số liệu thống kê 300 s và xoá chủ động khi ticket thay đổi.
- Trong test dùng chế độ chạy ngay (`CELERY_TASK_ALWAYS_EAGER`) và cache bộ nhớ, nên test không cần Redis.

## Hệ quả
- **(+)** Request trả về ngay; việc nặng chạy ở worker, có log và thử lại.
- **(+)** Một dịch vụ Redis dùng cho cả hàng đợi và cache.
- **(−)** Thêm 2 tiến trình phải chạy và giám sát (worker, beat); trên Windows worker phải chạy `--pool=solo`.
- **(−)** Redis dừng thì email, xuất Excel và webhook dừng theo; `/healthz/` báo lỗi để phát hiện sớm.
