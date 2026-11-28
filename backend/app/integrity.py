"""Ledger integrity check (NFR-INT-004), e.g. after a restore. Exit code 1 if differences are found.

Run: docker compose exec backend python -m app.integrity
"""
import json
import sys

from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models.auth import AuditLog, Branch
from app.models.contracts import PawnContract, Payment
from app.services import collections, registry  # noqa: F401


def main() -> int:
    with SessionLocal() as db:
        ok = True
        for b in db.execute(select(Branch)).scalars():
            r = collections.integrity_check(db, b.id)
            counts = {"contracts": db.execute(select(func.count()).select_from(PawnContract)).scalar(),
                      "payments": db.execute(select(func.count()).select_from(Payment)).scalar(),
                      "audit_entries": db.execute(select(func.count()).select_from(AuditLog)).scalar()}
            print(json.dumps({"branch": b.code, **counts, **r}, default=str, indent=2))
            ok = ok and not r["differences"]
    print("INTEGRITY OK" if ok else "INTEGRITY DIFFERENCES FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
