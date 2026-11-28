"""Private file uploads (FR-CUS-009, FR-ITM-005, NFR-SEC-011)."""
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.context import Actor
from app.core.errors import ApiError
from app.core.storage import EXTENSIONS, sha256, sniff_content_type, storage
from app.models.customers import StoredFile


def store_upload(db: Session, actor: Actor, data: bytes, filename: str, allowed: tuple[str, ...]) -> StoredFile:
    if len(data) == 0:
        raise ApiError(422, "VALIDATION_ERROR", "Empty file")
    if len(data) > get_settings().max_upload_bytes:
        raise ApiError(413, "VALIDATION_ERROR", f"File exceeds {get_settings().max_upload_bytes // (1024 * 1024)} MB")
    ctype = sniff_content_type(data)
    if ctype not in allowed:
        raise ApiError(415, "VALIDATION_ERROR", f"File type not allowed. Allowed: {', '.join(allowed)}")
    key = storage().put(data, EXTENSIONS[ctype])
    f = StoredFile(branch_id=actor.branch_id, storage_key=key, original_name=(filename or "upload")[:255],
                   content_type=ctype, size_bytes=len(data), sha256=sha256(data), uploaded_by=actor.user_id)
    db.add(f)
    db.flush()
    return f


def store_generated(db: Session, actor: Actor, data: bytes, filename: str, ctype: str = "application/pdf",
                    branch_id: uuid.UUID | None = None) -> StoredFile:
    key = storage().put(data, EXTENSIONS.get(ctype, ".bin"))
    f = StoredFile(branch_id=branch_id or actor.branch_id, storage_key=key, original_name=filename[:255],
                   content_type=ctype, size_bytes=len(data), sha256=sha256(data), uploaded_by=actor.user_id)
    db.add(f)
    db.flush()
    return f


def read(f: StoredFile) -> bytes:
    return storage().get(f.storage_key)
