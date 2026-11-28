"""Concurrency-safe document numbering (FR-CFG-006, BR-CTR-001). Numbers are never reused."""
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.auth import Branch
from app.models.config import NumberingSequence

# Default patterns (technical setting, SRS FR-CTR-003 example PC-{BR}-{YYYY}-{SEQ:6}). Override via setting
# numbering.patterns (SYSADMIN). Period key resets the sequence per year where {YYYY} is used.
DEFAULT_PATTERNS = {
    "customer": "CU-{BR}-{SEQ:6}",
    "item": "IT-{BR}-{YYYY}-{SEQ:6}",
    "draft": "DR-{BR}-{YYYY}-{SEQ:6}",
    "contract": "PC-{BR}-{YYYY}-{SEQ:6}",
    "ticket": "PT-{BR}-{YYYY}-{SEQ:6}",
    "receipt": "RC-{BR}-{YYYY}-{SEQ:6}",
    "refund": "RF-{BR}-{YYYY}-{SEQ:5}",
    "notice": "NT-{BR}-{YYYY}-{SEQ:5}",
    "disposal": "DS-{BR}-{YYYY}-{SEQ:5}",
    "release": "RL-{BR}-{YYYY}-{SEQ:6}",
    "session": "CS-{BR}-{YYYY}-{SEQ:5}",
    "transfer": "TR-{BR}-{YYYY}-{SEQ:5}",
    "expense": "EX-{BR}-{YYYY}-{SEQ:5}",
    "approval": "AP-{BR}-{YYYY}-{SEQ:6}",
    "document": "DOC-{BR}-{YYYY}-{SEQ:7}",
    "count": "SC-{BR}-{YYYY}-{SEQ:4}",
}


def _render(pattern: str, branch_code: str, today: date, seq: int) -> str:
    out = pattern.replace("{BR}", branch_code).replace("{YYYY}", f"{today.year:04d}").replace("{MM}", f"{today.month:02d}")
    import re
    m = re.search(r"\{SEQ:(\d+)\}", out)
    if m:
        out = out.replace(m.group(0), str(seq).zfill(int(m.group(1))))
    else:
        out = out.replace("{SEQ}", str(seq))
    return out


def next_number(db: Session, branch_id: uuid.UUID, key: str, today: date, patterns: dict | None = None) -> str:
    if patterns is None:   # FR-CFG-006: technical setting numbering.patterns overrides the defaults
        from app.services import settings as settings_svc
        patterns = settings_svc.get(db, "numbering.patterns", {}) or {}
    pattern = patterns.get(key) or DEFAULT_PATTERNS[key]
    period = str(today.year) if "{YYYY}" in pattern else "ALL"
    db.execute(insert(NumberingSequence).values(id=uuid.uuid4(), branch_id=branch_id, sequence_key=key,
                                                period_key=period, next_value=1)
               .on_conflict_do_nothing(constraint="uq_numbering"))
    row = db.execute(select(NumberingSequence).where(
        NumberingSequence.branch_id == branch_id, NumberingSequence.sequence_key == key,
        NumberingSequence.period_key == period).with_for_update()).scalar_one()
    seq = row.next_value
    row.next_value = seq + 1
    code = db.get(Branch, branch_id).code
    return _render(pattern, code, today, seq)
