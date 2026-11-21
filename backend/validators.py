import re
from pathlib import Path

from backend.plate_format import format_confirmed_plate

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024


class ValidationError(ValueError):
    pass


def normalize_rfid_uid(value: str) -> str:
    code = value.strip()
    if not re.fullmatch(r"[0-9A-Fa-f]{1,64}", code):
        raise ValidationError("Mã thẻ RFID phải gồm các chữ số hoặc ký tự A–F (tối đa 64 ký tự).")
    return code.upper()


def validate_image_extension(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError("Unsupported image format")
    return suffix


def validate_upload_size(size_bytes: int) -> int:
    if size_bytes <= 0:
        raise ValidationError("Empty upload is not allowed")
    if size_bytes > MAX_UPLOAD_SIZE_BYTES:
        raise ValidationError("Uploaded file is too large")
    return size_bytes


def validate_ticket_id(ticket_id: str) -> str:
    clean = (ticket_id or "").strip()
    if not clean:
        raise ValidationError("Ticket ID is required")
    if len(clean) > 64:
        raise ValidationError("Ticket ID is too long")
    return clean


def validate_plate_text(plate_text: str) -> str:
    clean = (plate_text or "").strip()
    if not clean:
        raise ValidationError("Plate text is required")
    if len(clean) > 32:
        raise ValidationError("Plate text is too long")

    formatted = format_confirmed_plate(clean)
    if not formatted:
        raise ValidationError(
            "Invalid plate text: Biển số thiếu hoặc sai ký tự; hãy đối chiếu ảnh và nhập đầy đủ."
        )
    return formatted
