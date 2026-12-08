from pathlib import Path

from django.core.exceptions import ValidationError

ALLOWED_EXTENSIONS = ("png", "jpg", "jpeg", "pdf", "docx")
MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_FILES_PER_UPLOAD = 5
MAX_FILES_PER_TICKET = 5
MAX_ORIGINAL_NAME_LENGTH = 255


def safe_original_name(name: str) -> str:
    cleaned = Path(name).name.replace("\x00", "").strip()
    if len(cleaned) <= MAX_ORIGINAL_NAME_LENGTH:
        return cleaned
    suffix = Path(cleaned).suffix[:20]
    stem = cleaned[: MAX_ORIGINAL_NAME_LENGTH - len(suffix)]
    return f"{stem}{suffix}"


FILE_SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "pdf": (b"%PDF-",),
    "docx": (b"PK\x03\x04",),
}


def file_extension(name: str) -> str:
    return Path(name).suffix.lower().lstrip(".")


def has_valid_signature(uploaded) -> bool:
    """Kiểm tra vài byte đầu tệp có khớp định dạng theo đuôi tệp hay không."""
    signatures = FILE_SIGNATURES.get(file_extension(uploaded.name), ())
    position = uploaded.tell() if hasattr(uploaded, "tell") else 0
    uploaded.seek(0)
    head = uploaded.read(8)
    uploaded.seek(position)
    return any(head.startswith(sig) for sig in signatures)


def validate_attachment(uploaded) -> None:
    if file_extension(uploaded.name) not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ValidationError(
            f"Tệp “{uploaded.name}” sai định dạng. Chỉ cho phép: {allowed}.",
            code="invalid_extension",
        )
    if uploaded.size > MAX_FILE_SIZE:
        raise ValidationError(f"Tệp “{uploaded.name}” vượt quá 5 MB.", code="file_too_large")
    if not has_valid_signature(uploaded):
        raise ValidationError(
            f"Nội dung tệp “{uploaded.name}” không đúng với định dạng "
            f"{file_extension(uploaded.name)}.",
            code="invalid_content",
        )
