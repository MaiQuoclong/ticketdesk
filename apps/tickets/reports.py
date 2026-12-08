from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

from . import selectors

REPORTS_DIR = "reports"
HEADERS = [
    "Mã",
    "Tiêu đề",
    "Danh mục",
    "Độ ưu tiên",
    "Trạng thái",
    "Người tạo",
    "Người xử lý",
    "Ngày tạo",
    "Ngày giải quyết",
]
COLUMN_WIDTHS = [12, 50, 20, 12, 14, 16, 16, 20, 20]


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _naive(value: datetime | None) -> datetime | None:
    return timezone.localtime(value).replace(tzinfo=None) if value else None


def _safe_excel_text(value: str) -> str:
    """Trung hoà chuỗi bắt đầu bằng ký tự công thức để tránh Excel Formula Injection."""
    if value and value.lstrip().startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def report_path(name: str) -> Path:
    base_dir = (Path(settings.MEDIA_ROOT) / REPORTS_DIR).resolve()
    if not name:
        return base_dir
    if Path(name).name != name:
        raise ValueError("Tên tệp báo cáo không hợp lệ.")
    target = (base_dir / name).resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError("Đường dẫn tệp báo cáo không hợp lệ.")
    return target


def delete_old_reports(max_age_hours: int) -> int:
    """Xoá tệp báo cáo cũ hơn số giờ cho trước, trả về số tệp đã xoá."""
    folder = Path(settings.MEDIA_ROOT) / REPORTS_DIR
    if not folder.is_dir():
        return 0
    cutoff = timezone.now().timestamp() - max_age_hours * 3600
    deleted = 0
    for path in folder.glob("*.xlsx"):
        if path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            deleted += 1
    return deleted


def build_tickets_report(date_from: date, date_to: date, name: str) -> tuple[Path, int]:
    """Ghi danh sách ticket trong khoảng ngày ra tệp .xlsx, trả về đường dẫn và số dòng."""
    path = report_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Tickets")
    for index, width in enumerate(COLUMN_WIDTHS):
        sheet.column_dimensions[chr(ord("A") + index)].width = width

    bold = Font(bold=True)
    header = []
    for title in HEADERS:
        cell = WriteOnlyCell(sheet, value=title)
        cell.font = bold
        header.append(cell)
    sheet.append(header)

    rows = 0
    for ticket in selectors.tickets_created_between(date_from, date_to).iterator(chunk_size=2000):
        sheet.append(
            [
                ticket.short_id,
                _safe_excel_text(ticket.title),
                _safe_excel_text(ticket.category.name) if ticket.category else "",
                ticket.get_priority_display(),
                ticket.get_status_display(),
                _safe_excel_text(ticket.created_by.username),
                _safe_excel_text(ticket.assignee.username) if ticket.assignee else "",
                _naive(ticket.created_at),
                _naive(ticket.resolved_at),
            ]
        )
        rows += 1

    workbook.save(path)
    return path, rows
