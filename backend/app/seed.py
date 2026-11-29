"""Idempotent base seed: branch, permissions, roles (SRS Appendix A defaults), settings catalogue, templates and
the initial SYSADMIN. Contains NO business policy values beyond the SRS-labelled control defaults.

Run: python -m app.seed
"""
import logging
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.permissions import PERMISSIONS, ROLES
from app.core.security import hash_password, password_problems
from app.models.auth import Branch, Permission, Role, RolePermission, User, UserRole
from app.models.config import DocumentTemplate

log = logging.getLogger("psms.seed")

TEMPLATES = {
    "CONTRACT": "Pawn Contract",
    "TICKET": "Pawn Ticket",
    "LOAN_RECEIPT": "Loan Disbursement Receipt",
    "PAYMENT_RECEIPT": "Payment Receipt",
    "RENEWAL": "Renewal Agreement",
    "REDEMPTION_RECEIPT": "Redemption Receipt",
    "NOTICE": "Customer Notice",
    "STATEMENT": "Contract Statement",
    "CUSTOMER_STATEMENT": "Customer Statement",
    "DISPOSAL_RECEIPT": "Disposal Proceeds Receipt",
    "RECONCILIATION": "Cash Reconciliation Report",
    "REFUND_RECEIPT": "Refund Receipt",
}
TEMPLATES_KM = {
    "CONTRACT": "កិច្ចសន្យាបញ្ចាំ",
    "TICKET": "សំបុត្របញ្ចាំ",
    "LOAN_RECEIPT": "បង្កាន់ដៃបើកប្រាក់កម្ចី",
    "PAYMENT_RECEIPT": "បង្កាន់ដៃបង់ប្រាក់",
    "RENEWAL": "កិច្ចព្រមព្រៀងបន្ត",
    "REDEMPTION_RECEIPT": "បង្កាន់ដៃលោះ",
    "NOTICE": "សេចក្ដីជូនដំណឹងដល់អតិថិជន",
    "STATEMENT": "របាយការណ៍កិច្ចសន្យា",
    "CUSTOMER_STATEMENT": "របាយការណ៍គណនីអតិថិជន",
    "DISPOSAL_RECEIPT": "បង្កាន់ដៃប្រាក់ចំណូលពីការលក់ចេញ",
    "RECONCILIATION": "របាយការណ៍ផ្ទៀងផ្ទាត់សាច់ប្រាក់",
    "REFUND_RECEIPT": "បង្កាន់ដៃសងប្រាក់វិញ",
}
PLACEHOLDER_LEGAL_KM = ("[តម្រូវឱ្យមានលក្ខខណ្ឌផ្លូវច្បាប់ដែលផ្ដល់ដោយម្ចាស់ហាង។ អត្ថបទជំនួសនេះមិនទាន់ត្រូវបានពិនិត្យដោយទីប្រឹក្សាច្បាប់ទេ "
                        "(OQ-03)។ សូមជំនួសតាមរយៈ ការកំណត់ → គំរូឯកសារ មុនពេលប្រើប្រាស់ក្នុងប្រតិបត្តិការ។]")
PLACEHOLDER_LEGAL = ("[Owner-supplied legal terms required. This placeholder has not been reviewed by the legal adviser "
                     "(OQ-03). Replace via Settings → Document templates before operational use.]")


def seed(db) -> dict:
    s = get_settings()
    out = {}
    branch = db.execute(select(Branch).limit(1)).scalar_one_or_none()
    if branch is None:
        branch = Branch(code="01", name_en="Main Branch", timezone="Asia/Phnom_Penh", default_currency="USD")
        db.add(branch)
        db.flush()
        out["branch"] = "created"
    perms = {p.code: p for p in db.execute(select(Permission)).scalars()}
    for code, (module, desc, sensitive, _roles) in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, module=module, description=desc, is_sensitive=sensitive)
            db.add(perms[code])
    db.flush()
    roles = {r.code: r for r in db.execute(select(Role)).scalars()}
    for code, name in ROLES.items():
        if code not in roles:
            roles[code] = Role(code=code, name=name, is_system=True,
                               description="SRS §1.6 role; permission assignment is a proposed default (OQ-16)")
            db.add(roles[code])
            db.flush()
            for pcode, (_m, _d, _s, default_roles) in PERMISSIONS.items():
                if code in default_roles:
                    db.add(RolePermission(role_id=roles[code].id, permission_id=perms[pcode].id,
                                          reason="Seed: SRS Appendix A proposed default"))
    db.flush()
    from app.services import settings as settings_svc
    settings_svc.seed(db)
    for lang, titles, legal in (("en", TEMPLATES, PLACEHOLDER_LEGAL), ("km", TEMPLATES_KM, PLACEHOLDER_LEGAL_KM)):
        for doc_type, title in titles.items():
            if not db.execute(select(DocumentTemplate.id).where(DocumentTemplate.doc_type == doc_type,
                                                                DocumentTemplate.language == lang)).first():
                db.add(DocumentTemplate(doc_type=doc_type, language=lang, version=1, title=title,
                                        legal_text=legal if doc_type in ("CONTRACT", "TICKET", "RENEWAL", "NOTICE") else "",
                                        footer_text="", status="ACTIVE"))
                out.setdefault("templates", []).append(f"{doc_type}/{lang}")
    admin = db.execute(select(User).where(User.username == s.initial_admin_username)).scalar_one_or_none()
    if admin is None:
        pw = s.initial_admin_password
        if not pw:
            log.warning("INITIAL_ADMIN_PASSWORD not set; initial SYSADMIN not created")
        else:
            problems = password_problems(pw, s.initial_admin_username)
            if problems:
                raise SystemExit("INITIAL_ADMIN_PASSWORD rejected: " + "; ".join(problems))
            admin = User(branch_id=branch.id, username=s.initial_admin_username, display_name="System Administrator",
                         password_hash=hash_password(pw), status="ACTIVE", must_change_password=True)
            db.add(admin)
            db.flush()
            db.add(UserRole(user_id=admin.id, role_id=roles["SYSADMIN"].id, reason="Initial administrator"))
            out["admin"] = "created"
    return out


def main():
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        result = seed(db)
        db.commit()
    print("seed:", result or "up to date")


if __name__ == "__main__":
    sys.exit(main())
