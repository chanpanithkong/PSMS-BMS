"""ILLUSTRATIVE development data — NOT approved business policy.

Loads the SRS §4.5.6 illustrative parameters (3 % per month, 30-day term, 7-day grace, 0.1 %/day overdue, etc.)
through the real services, including policy approvals performed by two separate demo owners, so the full workflow
can be exercised. Refuses to run when APP_ENV=production.

Run:  python -m app.seed_demo            (inside the backend container: docker compose exec backend python -m app.seed_demo)
Writes the demo user passwords to stdout only once.
"""
import secrets
import sys
from decimal import Decimal

from sqlalchemy import select

from app.core.config import get_settings
from app.core.context import Actor
from app.core.db import SessionLocal
from app.core.deps import load_permissions
from app.models.auth import Branch, User
from app.models.config import CashDrawer, ItemCategory, LoanProduct, StorageLocation
from app.services import approvals, auth, products, registry  # noqa: F401
from app.services import settings as settings_svc

DEMO_USERS = [("demo.owner", "OWNER"), ("demo.owner2", "OWNER"), ("demo.manager", "MANAGER"), ("demo.officer", "LOAN_OFFICER"),
              ("demo.cashier", "CASHIER"), ("demo.custodian", "CUSTODIAN"), ("demo.accountant", "ACCOUNTANT"), ("demo.auditor", "AUDITOR")]

POLICIES = {
    "calc.enabled_methods": ["M1", "M2", "M3", "M4"],
    "currency.enabled": ["USD", "KHR"],
    "payment.methods": ["CASH", "BANK_TRANSFER", "MOBILE_WALLET"],
    "customer.accepted_id_types": ["NATIONAL_ID", "PASSPORT", "DRIVING_LICENCE"],
    "customer.id_verification_required": True,
    "approval.loan_threshold": {"USD": "1000.00", "KHR": "4000000"},
    "cash.difference_tolerance": {"USD": "1.00", "KHR": "4000"},
    "cash.transfer_threshold": {"USD": "2000.00", "KHR": "8000000"},
    "release.lost_ticket_requires_approval": True,
    "disposal.methods": ["RETAIL_SALE", "AUCTION"],
    "forfeiture.policy": {"days_after_grace": 30, "required_notice_types": ["FINAL_PRE_FORFEITURE"], "waiting_period_days": 7,
                          "recent_payment_exclusion_days": 14, "legal_check_required": True},
}

PRODUCT = {
    "code": "DEMO-M2", "name": "ILLUSTRATIVE — 3 % per month, 30 days", "description": "SRS §4.5.6 illustrative values; not approved.",
    "currency": "USD", "interest_method": "M2", "rate": Decimal("0.03"), "rate_unit": "PER_MONTH", "day_count_basis": "DIV_30",
    "period_type": None, "period_days": None, "min_charge_days": 0, "term_length": 30, "term_unit": "DAYS",
    "maturity_adjustment": "NONE", "grace_days": 7, "interest_accrual_end": "NONE", "flat_post_maturity": None,
    "overdue_rule": {"type": "DAILY_PERCENT_PRINCIPAL", "rate": "0.001"}, "early_redemption_rule": "INTEREST_TO_DATE",
    "renewal_rule": {"required_components": ["INTEREST", "FEE", "OVERDUE"], "new_term_basis": "RENEWAL_DATE", "max_renewals": 3,
                     "principal_reduction_allowed": True, "capitalisation": False, "post_grace_requires_approval": True,
                     "terms_source": "CURRENT_TERMS"},
    "allocation_order": ["FEE", "OVERDUE", "INTEREST", "PRINCIPAL"], "rounding_mode": "HALF_UP", "cash_rounding_unit": None,
    "min_principal": Decimal("10.00"), "max_principal": Decimal("10000.00"), "max_ltv": Decimal("0.80"),
    "partial_payment_allowed": True, "min_partial_payment": None, "charges_only_payment_allowed": True,
    "overpayment_credit_allowed": False, "legal_review_reference": "ILLUSTRATIVE — no legal review", "is_illustrative": True,
}
FEES = [{"fee_code": "RENEWAL", "name": "Renewal fee (illustrative)", "trigger": "RENEWAL", "calc_type": "FIXED", "value": Decimal("2.00")}]

CATEGORIES = [
    ("GOLD", "Gold", [{"key": "karat", "label": "Karat", "type": "number", "required": True},
                      {"key": "weight_g", "label": "Weight", "type": "number", "required": True, "unit": "g"}], ["Hallmark visible", "Clasp works"], 1),
    ("JEWEL", "Jewellery", [{"key": "material", "label": "Material", "type": "text", "required": True},
                            {"key": "stones", "label": "Stone information", "type": "text"}], ["Stones secure"], 1),
    ("ELEC", "Electronics", [{"key": "imei", "label": "IMEI / serial verified", "type": "boolean"}], ["Powers on", "Charger included"], 1),
    ("WATCH", "Watches", [{"key": "movement", "label": "Movement", "type": "select", "options": ["Quartz", "Automatic", "Manual"]}], ["Running"], 1),
]


def actor_for(db, username) -> Actor:
    u = db.execute(select(User).where(User.username == username)).scalar_one()
    roles, perms, bands = load_permissions(db, u.id)
    return Actor(user_id=u.id, username=u.username, branch_id=u.branch_id, roles=roles, permissions=perms, bands=bands,
                 business_date=settings_svc.business_date(db), branch_ids=[u.branch_id])


def main():
    if get_settings().is_production:
        sys.exit("Refusing to load illustrative demo data when APP_ENV=production")
    created = {}
    with SessionLocal() as db:
        admin_name = get_settings().initial_admin_username
        admin = actor_for(db, admin_name)
        for username, role in DEMO_USERS:
            if not db.execute(select(User).where(User.username == username)).first():
                pw = "Demo-" + secrets.token_urlsafe(12)
                u = auth.create_user(db, admin, username, username.replace("demo.", "Demo ").title(), None, [role], pw, "Illustrative demo user")
                u.must_change_password = False
                created[username] = pw
        db.flush()
        mgr, owner, owner2 = actor_for(db, "demo.manager"), actor_for(db, "demo.owner"), actor_for(db, "demo.owner2")
        for key, value in POLICIES.items():
            if settings_svc.get(db, key) is None:
                row = settings_svc.propose(db, mgr, key, value, "ILLUSTRATIVE demo configuration", "ILLUSTRATIVE")
                approvals.decide(db, owner, row.approval_request_id, "APPROVE", "Demo approval")
        if not db.execute(select(LoanProduct).where(LoanProduct.code == PRODUCT["code"])).first():
            p = products.create(db, mgr, dict(PRODUCT), [dict(f) for f in FEES])
            _, req = products.submit(db, mgr, p.id, "Illustrative demo product")
            approvals.decide(db, owner2, req.id, "APPROVE", "Demo approval")
        for code, name, schema, checklist, photos in CATEGORIES:
            if not db.execute(select(ItemCategory).where(ItemCategory.code == code)).first():
                db.add(ItemCategory(code=code, name_en=name, attribute_schema=schema, condition_checklist=checklist,
                                    min_photos=photos, is_illustrative=True))
        branch = db.execute(select(Branch)).scalars().first()
        for code, name, t in [("VAULT-A", "Main vault", "VAULT"), ("SAFE-1", "Jewellery safe", "SAFE"), ("SHELF-E1", "Electronics shelf", "SHELF")]:
            if not db.execute(select(StorageLocation).where(StorageLocation.code == code)).first():
                db.add(StorageLocation(branch_id=branch.id, code=code, name=name, type=t))
        for code, cur in [("D1-USD", "USD"), ("D2-USD", "USD"), ("D3-KHR", "KHR")]:
            if not db.execute(select(CashDrawer).where(CashDrawer.code == code)).first():
                db.add(CashDrawer(branch_id=branch.id, code=code, name=f"Counter drawer {code}", currency=cur))
        db.commit()
    print("Illustrative demo data loaded (NOT approved policy).")
    for u, pw in created.items():
        print(f"  {u:18} {pw}")
    if not created:
        print("  Demo users already existed; passwords unchanged.")


if __name__ == "__main__":
    main()
