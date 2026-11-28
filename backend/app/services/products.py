"""Loan products — versioned policy configuration (FR-CFG-001/002/010, FR-CALC-013, BR-INT-001)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit, snapshot
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ZERO
from app.models.config import Holiday, LoanProduct, ProductFee
from app.services import approvals
from app.services import settings as settings_svc

PRODUCT_FIELDS = ["name", "description", "currency", "interest_method", "rate", "rate_unit", "day_count_basis",
                  "period_type", "period_days", "min_charge_days", "term_length", "term_unit", "maturity_adjustment",
                  "grace_days", "interest_accrual_end", "flat_post_maturity", "overdue_rule", "early_redemption_rule",
                  "renewal_rule", "allocation_order", "rounding_mode", "cash_rounding_unit", "min_principal",
                  "max_principal", "max_ltv", "partial_payment_allowed", "min_partial_payment",
                  "charges_only_payment_allowed", "overpayment_credit_allowed", "legal_review_reference"]
FEE_FIELDS = ["fee_code", "name", "trigger", "calc_type", "value", "tiers", "min_amount", "max_amount",
              "deduct_from_disbursement", "waivable"]


def _d(v):
    return None if v is None or v == "" else Decimal(str(v))


def fee_defs(fees: list) -> tuple[E.FeeDef, ...]:
    out = []
    for f in fees:
        g = f if isinstance(f, dict) else {k: getattr(f, k) for k in FEE_FIELDS}
        out.append(E.FeeDef(g["fee_code"], g["trigger"], g["calc_type"], _d(g.get("value")) or ZERO,
                            tuple(g.get("tiers") or ()), _d(g.get("min_amount")), _d(g.get("max_amount")),
                            bool(g.get("deduct_from_disbursement")), bool(g.get("waivable"))))
    return tuple(out)


def overdue_rule(d: dict | None) -> E.OverdueRule:
    d = d or {"type": "NONE"}
    return E.OverdueRule(d.get("type", "NONE"), _d(d.get("rate")), _d(d.get("amount")),
                         int(d["period_days"]) if d.get("period_days") else None, _d(d.get("cap")))


def renewal_rule(d: dict) -> E.RenewalRule:
    return E.RenewalRule(tuple(d.get("required_components") or ()), d.get("new_term_basis", ""),
                         int(d.get("max_renewals", 0)), bool(d.get("principal_reduction_allowed")),
                         bool(d.get("capitalisation")), bool(d.get("post_grace_requires_approval", True)),
                         d.get("terms_source", "CURRENT_TERMS"))


def params_from_product(p: LoanProduct, fees: list[ProductFee]) -> dict:
    """Full copy of the product's calculation parameters stored on each contract term version (FR-CTR-005)."""
    def j(v):
        return str(v) if isinstance(v, Decimal) else v
    out = {k: j(getattr(p, k)) for k in PRODUCT_FIELDS if k not in ("name", "description", "legal_review_reference")}
    out["fees"] = [{k: j(getattr(f, k)) for k in FEE_FIELDS} for f in fees]
    out["product_name"] = p.name
    out["legal_review_reference"] = p.legal_review_reference
    out["is_illustrative"] = p.is_illustrative
    return out


def terms_from_params(prm: dict, *, start: date, accrual_start: date, maturity: date, grace_end_date: date,
                      principal: Decimal) -> E.Terms:
    return E.Terms(
        currency=prm["currency"], interest_method=prm["interest_method"], rate=Decimal(prm["rate"]),
        rate_unit=prm["rate_unit"], day_count_basis=prm.get("day_count_basis"), period_type=prm.get("period_type"),
        period_days=prm.get("period_days"), min_charge_days=int(prm["min_charge_days"]),
        term_length=int(prm["term_length"]), term_unit=prm["term_unit"], maturity_adjustment=prm["maturity_adjustment"],
        grace_days=int(prm["grace_days"]), interest_accrual_end=prm["interest_accrual_end"],
        flat_post_maturity=prm.get("flat_post_maturity"), early_redemption_rule=prm["early_redemption_rule"],
        overdue_rule=overdue_rule(prm.get("overdue_rule")), renewal_rule=renewal_rule(prm["renewal_rule"]),
        allocation_order=tuple(prm["allocation_order"]), rounding_mode=prm["rounding_mode"],
        cash_rounding_unit=_d(prm.get("cash_rounding_unit")), partial_payment_allowed=bool(prm["partial_payment_allowed"]),
        min_partial_payment=_d(prm.get("min_partial_payment")),
        charges_only_payment_allowed=bool(prm["charges_only_payment_allowed"]),
        overpayment_credit_allowed=bool(prm["overpayment_credit_allowed"]), fees=fee_defs(prm.get("fees") or []),
        start_date=start, accrual_start_date=accrual_start, maturity_date=maturity, grace_end_date=grace_end_date,
        principal_at_start=principal)


def calendar(db: Session, branch_id: uuid.UUID) -> tuple[list[date], list[int]]:
    hol = list(db.execute(select(Holiday.date).where(Holiday.branch_id == branch_id)).scalars())
    return hol, settings_svc.get(db, "business.non_working_weekdays", []) or []


def terms_for_start(db: Session, prm: dict, branch_id: uuid.UUID, start: date, principal: Decimal,
                    accrual_start: date | None = None) -> E.Terms:
    hol, nww = calendar(db, branch_id)
    mat = E.maturity_date(start, int(prm["term_length"]), prm["term_unit"], prm["maturity_adjustment"], hol, nww)
    return terms_from_params(prm, start=start, accrual_start=accrual_start or start, maturity=mat,
                             grace_end_date=E.grace_end(mat, int(prm["grace_days"])), principal=principal)


def validate(db: Session, data: dict, fees: list[dict], *, for_submit: bool) -> list[str]:
    prm = {**{k: data.get(k) for k in PRODUCT_FIELDS}, "fees": fees}
    problems = []
    try:
        t = terms_for_start(db, {**prm, "rate": str(data["rate"])}, uuid.uuid4(), date(2000, 1, 1), Decimal("1"))
        problems += E.validate_terms(t)
    except (KeyError, TypeError, ValueError, E.CalculationError) as exc:
        problems.append(f"Invalid product definition: {exc}")
    for f in fees:
        if f.get("trigger") == "STORAGE_PERIOD":
            problems.append(f"Fee {f.get('fee_code')}: STORAGE_PERIOD fees are not supported in this release")
    if data.get("min_principal") is not None and data.get("max_principal") is not None and data["max_principal"] < data["min_principal"]:
        problems.append("max_principal must be at least min_principal")
    if data.get("max_ltv") is not None and not (Decimal("0") < Decimal(str(data["max_ltv"])) <= Decimal("5")):
        problems.append("max_ltv must be a fraction greater than 0 (e.g. 0.70 = 70 %)")
    if for_submit:
        enabled = settings_svc.require(db, "calc.enabled_methods")
        if data["interest_method"] not in enabled:
            problems.append(f"Interest method {data['interest_method']} is not enabled by approved policy (BR-INT-001)")
        currencies = settings_svc.require(db, "currency.enabled")
        if data["currency"] not in currencies:
            problems.append(f"Currency {data['currency']} is not an enabled operating currency")
        max_rates = settings_svc.get(db, "calc.max_rates") or {}
        cap = max_rates.get(data["interest_method"])
        if cap is not None and Decimal(str(data["rate"])) > Decimal(cap):
            problems.append(f"Rate {data['rate']} exceeds the configured maximum {cap} for {data['interest_method']} (BR-INT-001)")
        rr = data.get("renewal_rule") or {}
        if rr.get("capitalisation") and not settings_svc.get(db, "calc.capitalisation_permitted", False):
            problems.append("Renewal capitalisation (M5) cannot be selected while capitalisation_permitted = false (BR-INT-004)")
    return problems


def _apply(p: LoanProduct, data: dict):
    for k in PRODUCT_FIELDS:
        if k in data:
            setattr(p, k, data[k])


def _replace_fees(db: Session, p: LoanProduct, fees: list[dict]):
    for f in db.execute(select(ProductFee).where(ProductFee.loan_product_id == p.id)).scalars():
        db.delete(f)
    db.flush()
    codes = set()
    for f in fees:
        if f["fee_code"] in codes:
            raise ApiError(422, "VALIDATION_ERROR", f"Duplicate fee code {f['fee_code']}")
        codes.add(f["fee_code"])
        db.add(ProductFee(loan_product_id=p.id, **{k: f.get(k) for k in FEE_FIELDS if k in f}))


def create(db: Session, actor: Actor, data: dict, fees: list[dict]) -> LoanProduct:
    code = data["code"].strip().upper()
    if db.execute(select(LoanProduct.id).where(LoanProduct.code == code)).first():
        raise ApiError(409, "CONFLICT", "Product code exists; create a new version of the existing product instead")
    problems = validate(db, data, fees, for_submit=False)
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems), errors=[{"field": "product", "message": x} for x in problems])
    p = LoanProduct(branch_id=actor.branch_id, code=code, version=1, status="DRAFT", created_by=actor.user_id,
                    is_illustrative=bool(data.get("is_illustrative")))
    _apply(p, data)
    db.add(p)
    db.flush()
    _replace_fees(db, p, fees)
    audit(db, actor, "product.create", entity_type="loan_product", entity_id=p.id, after={**snapshot(p), "fees": fees})
    return p


def get(db: Session, product_id: uuid.UUID) -> LoanProduct:
    p = db.get(LoanProduct, product_id)
    if p is None:
        raise not_found("Loan product")
    return p


def fees_of(db: Session, p: LoanProduct) -> list[ProductFee]:
    return list(db.execute(select(ProductFee).where(ProductFee.loan_product_id == p.id).order_by(ProductFee.fee_code)).scalars())


def update_draft(db: Session, actor: Actor, product_id: uuid.UUID, data: dict, fees: list[dict]) -> LoanProduct:
    p = get(db, product_id)
    if p.status not in ("DRAFT", "REJECTED"):
        raise invalid_state("Only draft products can be edited. Create a new version instead (FR-CFG-002).")
    merged = {**{k: getattr(p, k) for k in PRODUCT_FIELDS}, **data}
    problems = validate(db, merged, fees, for_submit=False)
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems), errors=[{"field": "product", "message": x} for x in problems])
    before = {**snapshot(p), "fees": [snapshot(f) for f in fees_of(db, p)]}
    _apply(p, data)
    p.status = "DRAFT"
    _replace_fees(db, p, fees)
    audit(db, actor, "product.update", entity_type="loan_product", entity_id=p.id, before=before,
          after={**snapshot(p), "fees": fees})
    return p


def new_version(db: Session, actor: Actor, product_id: uuid.UUID) -> LoanProduct:
    src = get(db, product_id)
    if db.execute(select(LoanProduct.id).where(LoanProduct.code == src.code, LoanProduct.status.in_(("DRAFT", "PENDING_APPROVAL")))).first():
        raise invalid_state("A draft or pending version of this product already exists")
    v = (db.execute(select(func.max(LoanProduct.version)).where(LoanProduct.code == src.code)).scalar() or 0) + 1
    p = LoanProduct(branch_id=src.branch_id, code=src.code, version=v, status="DRAFT", created_by=actor.user_id,
                    is_illustrative=src.is_illustrative)
    _apply(p, {k: getattr(src, k) for k in PRODUCT_FIELDS})
    db.add(p)
    db.flush()
    _replace_fees(db, p, [{k: getattr(f, k) for k in FEE_FIELDS} for f in fees_of(db, src)])
    audit(db, actor, "product.new_version", entity_type="loan_product", entity_id=p.id,
          after={"code": p.code, "version": v, "from": str(src.id)})
    return p


def submit(db: Session, actor: Actor, product_id: uuid.UUID, reason: str):
    p = get(db, product_id)
    if p.status not in ("DRAFT", "REJECTED"):
        raise invalid_state("Only draft products can be submitted")
    fees = [{k: getattr(f, k) for k in FEE_FIELDS} for f in fees_of(db, p)]
    problems = validate(db, {**{k: getattr(p, k) for k in PRODUCT_FIELDS}, "code": p.code}, fees, for_submit=True)
    if problems:
        raise rule("BR-INT-001", "; ".join(problems), errors=[{"field": "product", "message": x} for x in problems])
    p.status = "PENDING_APPROVAL"
    req = approvals.create(db, actor, "POLICY_CHANGE", "loan_product", p.id,
                           f"Activate loan product {p.code} v{p.version}", reason,
                           payload={"code": p.code, "version": p.version, "params": params_from_product(p, fees_of(db, p))},
                           exclude=[p.created_by])
    p.approval_request_id = req.id
    audit(db, actor, "product.submit", entity_type="loan_product", entity_id=p.id, approval_request_id=req.id, reason=reason)
    return p, req


def _exec_product(db: Session, actor: Actor, req) -> dict:
    p = db.execute(select(LoanProduct).where(LoanProduct.id == req.entity_id).with_for_update()).scalar_one()
    if p.status != "PENDING_APPROVAL":
        raise invalid_state("Product is not pending approval")
    for old in db.execute(select(LoanProduct).where(LoanProduct.code == p.code, LoanProduct.status == "ACTIVE")).scalars():
        old.status = "RETIRED"
    db.flush()
    p.status, p.approved_by, p.approved_at = "ACTIVE", actor.user_id, datetime.now(timezone.utc)
    p.effective_from = actor.business_date
    audit(db, actor, "product.activate", entity_type="loan_product", entity_id=p.id, approval_request_id=req.id,
          after={"code": p.code, "version": p.version})
    return {"product_id": str(p.id), "status": p.status}


def _reject_product(db: Session, actor: Actor, req) -> dict:
    p = db.get(LoanProduct, req.entity_id)
    if p and p.status == "PENDING_APPROVAL":
        p.status = "REJECTED"
    return {}


def retire(db: Session, actor: Actor, product_id: uuid.UUID, reason: str) -> LoanProduct:
    p = get(db, product_id)
    if p.status != "ACTIVE":
        raise invalid_state("Only active products can be retired")
    p.status = "RETIRED"
    audit(db, actor, "product.retire", entity_type="loan_product", entity_id=p.id, reason=reason)
    return p


approvals.register("POLICY_CHANGE:loan_product", _exec_product, _reject_product,
                   link=lambda r: f"/settings/products/{r.entity_id}")
