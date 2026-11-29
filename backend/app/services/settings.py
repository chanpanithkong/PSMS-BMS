"""Versioned configuration with approval (FR-CFG-005/007/010/011, CN-09).

POLICY keys: drafted by policy.manage, activated only through an approved POLICY_CHANGE request (OWNER).
TECHNICAL keys: changed directly by settings.manage (SYSADMIN), versioned and audited.
Unconfigured POLICY keys have no value; services needing them refuse with rule POLICY_NOT_CONFIGURED.
"""
from dataclasses import dataclass
from datetime import datetime, time as dtime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable
from zoneinfo import ZoneInfo, available_timezones

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, rule
from app.core.money import ISO_MINOR_UNITS, to_decimal
from app.models.config import Setting

PAYMENT_METHODS = ("CASH", "BANK_TRANSFER", "MOBILE_WALLET", "CARD", "OTHER")
CUSTOMER_OPTIONAL_FIELDS = ("full_name_km", "date_of_birth", "gender", "nationality", "address", "identification")
NOTICE_TYPES = ("MATURITY", "OVERDUE", "FINAL_PRE_FORFEITURE", "OTHER")
DISPOSAL_METHODS = ("RETAIL_SALE", "AUCTION", "SCRAP", "OTHER")


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _int(lo=0, hi=10_000_000, nullable=False):
    def f(v):
        if v is None and nullable:
            return None
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise ValueError(f"must be an integer between {lo} and {hi}")
        return v
    return f


def _subset(options, min_items=0):
    def f(v):
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ValueError("must be a list of codes")
        bad = [x for x in v if x not in options]
        if bad:
            raise ValueError(f"unknown values: {', '.join(bad)}")
        if len(v) < min_items:
            raise ValueError(f"select at least {min_items}")
        return list(dict.fromkeys(v))
    return f


def _str_list(v):
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and 0 < len(x.strip()) <= 40 for x in v):
        raise ValueError("must be a non-empty list of short names")
    return [x.strip().upper().replace(" ", "_") for x in v]


def _per_currency(v):
    if not isinstance(v, dict) or not v:
        raise ValueError("must map currency codes to decimal amounts")
    out = {}
    for cur, amt in v.items():
        if cur not in ISO_MINOR_UNITS:
            raise ValueError(f"unsupported currency {cur}")
        d = to_decimal(amt)
        if d < 0:
            raise ValueError("amounts must not be negative")
        out[cur] = str(d)
    return out


def _approver_rules(v):
    from app.models.auth import APPROVAL_TYPES
    if not isinstance(v, list):
        raise ValueError('must be a list of rules, e.g. [{"request_type": "LOAN_LIMIT", "currency": "USD", '
                         '"min_amount": "5000.00", "approvers": 2}]')
    out = []
    for r in v:
        if not isinstance(r, dict) or set(r) - {"request_type", "currency", "min_amount", "approvers"}:
            raise ValueError("each rule has request_type, approvers and optional currency and min_amount")
        if r.get("request_type") not in APPROVAL_TYPES:
            raise ValueError(f"unknown request type {r.get('request_type')}")
        n = r.get("approvers")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 5:
            raise ValueError("approvers must be a whole number from 1 to 5")
        rule_ = {"request_type": r["request_type"], "approvers": n}
        if r.get("currency") is not None:
            if r["currency"] not in ISO_MINOR_UNITS:
                raise ValueError(f"unsupported currency {r['currency']}")
            rule_["currency"] = r["currency"]
        if r.get("min_amount") is not None:
            if "currency" not in rule_:
                raise ValueError("a rule with min_amount must name its currency")
            d = to_decimal(r["min_amount"])
            if d < 0:
                raise ValueError("min_amount must not be negative")
            rule_["min_amount"] = str(d)
        out.append(rule_)
    return out


def _expense_categories(v):
    if not isinstance(v, list) or not v:
        raise ValueError('must be a list of categories, e.g. [{"code": "UTILITIES", "name": "Electricity and water"}]')
    seen, out = set(), []
    for c in v:
        if not isinstance(c, dict) or set(c) - {"code", "name"} or not c.get("code") or not c.get("name"):
            raise ValueError("each category needs a code and a name")
        code = str(c["code"]).strip().upper()
        if not code.replace("_", "").isalnum() or len(code) > 30 or code in seen:
            raise ValueError(f"invalid or duplicate category code {c['code']}")
        seen.add(code)
        out.append({"code": code, "name": str(c["name"]).strip()[:100]})
    return out


def _rates(v):
    if not isinstance(v, dict):
        raise ValueError("must map methods to maximum rates")
    out = {}
    for m, r in v.items():
        if m not in ("M1", "M2", "M3", "M4"):
            raise ValueError(f"unknown method {m}")
        d = to_decimal(r)
        if d < 0:
            raise ValueError("rates must not be negative")
        out[m] = str(d)
    return out


def _cutoff(v):
    if not isinstance(v, str) or len(v) != 5 or v[2] != ":":
        raise ValueError('must be a time HH:MM, e.g. "18:00"')
    try:
        t = dtime.fromisoformat(v)
    except ValueError:
        raise ValueError('must be a time HH:MM, e.g. "18:00"') from None
    if t < dtime(12, 0):
        raise ValueError("cut-off must be 12:00 or later (postings after it count for the next business date)")
    return v


def _tz(v):
    if not isinstance(v, str) or v not in available_timezones():
        raise ValueError("must be an IANA time zone, e.g. Asia/Phnom_Penh")
    return v


def _weekdays(v):
    if not isinstance(v, list) or not all(isinstance(x, int) and 0 <= x <= 6 for x in v):
        raise ValueError("must be a list of weekday numbers 0 (Mon) … 6 (Sun)")
    return sorted(set(v))


def _patterns(v):
    from app.core.numbering import DEFAULT_PATTERNS
    if not isinstance(v, dict):
        raise ValueError("must map sequence keys to patterns")
    for k, p in v.items():
        if k not in DEFAULT_PATTERNS:
            raise ValueError(f"unknown sequence {k}")
        if not isinstance(p, str) or "{SEQ" not in p or len(p) > 30:
            raise ValueError(f"pattern for {k} must include {{SEQ:n}} and be at most 30 characters")
    return v


def _forfeiture(v):
    if not isinstance(v, dict):
        raise ValueError("must be an object")
    out = {
        "days_after_grace": _int(0, 3650)(v.get("days_after_grace")),
        "required_notice_types": _subset(NOTICE_TYPES)(v.get("required_notice_types", [])),
        "waiting_period_days": _int(0, 3650)(v.get("waiting_period_days")),
        "recent_payment_exclusion_days": _int(0, 3650)(v.get("recent_payment_exclusion_days", 0)),
        "legal_check_required": _bool(v.get("legal_check_required", True)),
    }
    return out


def _reminders(v):
    """FR-MAT-003: {"days_before": [3], "at_maturity": true, "channels": ["SMS", "EMAIL"]}."""
    if not isinstance(v, dict):
        raise ValueError("must be an object")
    unknown = set(v) - {"days_before", "at_maturity", "channels"}
    if unknown:
        raise ValueError(f"unknown values: {', '.join(sorted(unknown))}")
    days = v.get("days_before", [])
    if not isinstance(days, list) or not all(isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 60 for d in days):
        raise ValueError("days_before must be a list of whole days from 1 to 60")
    out = {"days_before": sorted(set(days)), "at_maturity": _bool(v.get("at_maturity", True)),
           "channels": _subset(("SMS", "EMAIL"), 1)(v.get("channels", []))}
    if not out["days_before"] and not out["at_maturity"]:
        raise ValueError("choose at least one reminder day or at_maturity")
    return out


def _retention(v):
    """NFR-PRIV-004 (OQ-18): {"customer_years_after_last_activity": 10, "message_days": 365}."""
    if not isinstance(v, dict) or set(v) != {"customer_years_after_last_activity", "message_days"}:
        raise ValueError("must be an object with customer_years_after_last_activity and message_days")
    return {"customer_years_after_last_activity": _int(1, 50)(v["customer_years_after_last_activity"]),
            "message_days": _int(30, 3650)(v["message_days"])}


def _surplus(v):
    if v not in ("HOLD_FOR_CUSTOMER", "PAY_TO_CUSTOMER", "RETAIN_PER_POLICY"):
        raise ValueError("must be HOLD_FOR_CUSTOMER, PAY_TO_CUSTOMER or RETAIN_PER_POLICY")
    return v


@dataclass(frozen=True)
class SettingDef:
    key: str
    classification: str          # POLICY | TECHNICAL
    label: str
    description: str
    validator: Callable[[Any], Any]
    seed: Any = None             # None → UNCONFIGURED
    seed_note: str | None = None
    srs: str = ""
    approver: str = "Business Owner"
    unconfigured_behaviour: str = ""


CATALOGUE: dict[str, SettingDef] = {d.key: d for d in [
    SettingDef("business.timezone", "TECHNICAL", "Shop time zone", "Determines the business date.", _tz,
               "Asia/Phnom_Penh", "SRS AS-09 proposed default — confirm with technical administrator", "AS-09",
               "Technical administrator"),
    SettingDef("report.export_retention_hours", "TECHNICAL", "Background export retention (hours)",
               "Background report exports can be downloaded for this long; then the file is deleted.", _int(1, 720), 24,
               "Control parameter — 24 hours", "FR-RPT-007", "Technical administrator"),
    SettingDef("report.sync_export_max_rows", "TECHNICAL", "Largest export generated while waiting (rows)",
               "Excel/PDF exports with more rows run as background jobs instead (NFR-PERF-004).", _int(100, 1000000), 5000,
               "Control parameter — 5,000 rows", "FR-RPT-007", "Technical administrator"),
    SettingDef("auth.mfa_required_roles", "TECHNICAL", "Roles that must use two-step sign-in",
               "Users holding any of these roles must sign in with an authenticator code; those not yet enrolled set "
               "it up during sign-in. Example: [\"OWNER\", \"MANAGER\", \"SYSADMIN\", \"ACCOUNTANT\"].",
               _str_list, [], "Optional for everyone until the business owner decides", "FR-AUTH-010",
               "Business Owner, Technical administrator"),
    SettingDef("business.date_cutoff", "TECHNICAL", "Business-date cut-off time",
               "Postings at or after this local time count for the next business date (HH:MM, 12:00 or later). "
               "Cashiers should close sessions before the cut-off.", _cutoff, None, None, "FR-CFG-007",
               "Business Owner, Technical administrator",
               "No cut-off: the business date is the calendar date in the shop time zone (SRS default)."),
    SettingDef("business.non_working_weekdays", "TECHNICAL", "Non-working weekdays",
               "Used with holidays for FOLLOWING_BUSINESS_DAY maturity adjustment.", _weekdays, [],
               "No non-working weekdays until the shop manager confirms (AS-10)", "AS-10", "Shop manager"),
    SettingDef("numbering.patterns", "TECHNICAL", "Numbering patterns",
               "Overrides of default number patterns ({BR}, {YYYY}, {MM}, {SEQ:n}).", _patterns, {}, None,
               "FR-CFG-006", "Technical administrator"),
    SettingDef("payment.duplicate_window_minutes", "TECHNICAL", "Duplicate-payment warning window",
               "Same contract, amount and non-cash reference within this window requires confirmation.",
               _int(1, 10080), 1440, "Control parameter — 24 hours", "FR-PAY-007", "Technical administrator"),
    SettingDef("maturity.staff_alert_days", "TECHNICAL", "Staff maturity alert window (days)",
               "In-app staff tasks for contracts maturing within this window.", _int(0, 90), 7,
               "SRS FR-MAT-001 default window 7 days", "FR-MAT-001/003", "Shop manager"),
    SettingDef("calc.enabled_methods", "POLICY", "Enabled interest methods",
               "Interest methods products may use (M1–M4).", _subset(("M1", "M2", "M3", "M4"), 1), None, None,
               "BR-INT-001, OQ-04", "Business Owner, Legal Adviser, Accountant",
               "No loan product can be submitted for approval."),
    SettingDef("calc.max_rates", "POLICY", "Maximum rates per method (hard limits)",
               "Rates above these values are rejected.", _rates, None, None, "BR-INT-001, FR-CFG-001",
               "Business Owner, Legal Adviser", "No maximum rate is enforced (flagged on every product)."),
    SettingDef("calc.capitalisation_permitted", "POLICY", "Capitalisation of unpaid interest (M5) permitted",
               "Allows the M5 renewal option on products that enable it.", _bool, False,
               "SRS BR-INT-004: disabled unless legally permitted and approved", "BR-INT-004", "Business Owner, Legal Adviser"),
    SettingDef("contract.amendment_cost_increase_permitted", "POLICY", "Amendments may increase the customer's cost",
               "When off, contract amendments that raise the payoff (for example a higher rate or shorter grace) are "
               "refused.", _bool, False, "SRS FR-CTR-011 AC1: blocked unless explicitly permitted by policy",
               "FR-CTR-011", "Business Owner, Legal Adviser"),
    SettingDef("currency.enabled", "POLICY", "Operating currencies", "Currencies products and drawers may use.",
               _subset(tuple(ISO_MINOR_UNITS), 1), None, None, "OQ-06", "Accountant",
               "No product or cash drawer can be created."),
    SettingDef("payment.methods", "POLICY", "Accepted payment methods", "Non-cash methods always require a reference.",
               _subset(PAYMENT_METHODS, 1), None, None, "FR-PAY-004, OQ-14", "Business Owner, Accountant",
               "Only CASH is accepted."),
    SettingDef("customer.id_verification_required", "POLICY", "Verified, unexpired ID required for contracts",
               "BR-CUS-002.", _bool, None, None, "BR-CUS-002, OQ-13", "Business Owner, Legal Adviser",
               "Contracts cannot be submitted."),
    SettingDef("customer.accepted_id_types", "POLICY", "Accepted identification types", "BR-CUS-001.", _str_list,
               None, None, "BR-CUS-001, OQ-13", "Legal Adviser", "Identifications cannot be recorded."),
    SettingDef("customer.required_fields", "POLICY", "Additional mandatory customer fields",
               "Fields beyond name and primary phone.", _subset(CUSTOMER_OPTIONAL_FIELDS), None, None,
               "BR-CUS-001, NFR-PRIV-001", "Business Owner, Legal Adviser", "Only name and one primary phone are required."),
    SettingDef("renewal.reappraisal_required", "POLICY", "Re-appraise items before every renewal",
               "When on, each pledged item must be re-appraised during the current term before the contract can be "
               "renewed. Re-appraisal is always available; it never changes the original appraisal or the principal.",
               _bool, False, "SRS FR-REN-007 (Could): optional until the business owner requires it", "FR-REN-007",
               "Business Owner"),
    SettingDef("customer.photo_permitted", "POLICY", "Customer photographs permitted",
               "Staff may take or upload a photograph of the customer (stored as a sensitive customer document).", _bool,
               None, None, "FR-CUS-010, OQ-13", "Business Owner, Legal Adviser",
               "Customer photographs cannot be taken or uploaded."),
    SettingDef("customer.max_active_contracts", "POLICY", "Maximum active contracts per customer", "BR-ELG-001.",
               _int(1, 1000), None, None, "BR-ELG-001, OQ-24", "Business Owner", "No limit."),
    SettingDef("customer.max_exposure", "POLICY", "Maximum principal outstanding per customer", "BR-ELG-001.",
               _per_currency, None, None, "BR-ELG-001, OQ-24", "Business Owner", "No limit."),
    SettingDef("contract.max_items", "POLICY", "Maximum items per contract", "BR-ITM-004.", _int(1, 50), 1,
               "SRS AS-05: default 1 until policy confirmed", "BR-ITM-004, AS-05", "Business Owner"),
    SettingDef("approval.loan_threshold", "POLICY", "Loan amount approved without manager approval",
               "Loans above this principal require LOAN_LIMIT approval.", _per_currency, None, None,
               "BR-ELG-003, FR-CTR-002, OQ-16", "Business Owner", "Every loan requires approval."),
    SettingDef("approval.multi_approver_rules", "POLICY", "Requests that need more than one approver",
               "Rules by request type, optionally from an amount in a currency, e.g. "
               '[{"request_type": "LOAN_LIMIT", "currency": "USD", "min_amount": "5000.00", "approvers": 2}]. '
               "Each approver must be a different eligible user; the highest matching rule applies and is fixed when "
               "the request is raised.", _approver_rules, [],
               "One approver for every request until the business owner sets rules", "FR-CFG-005", "Business Owner"),
    SettingDef("cash.difference_tolerance", "POLICY", "Cash difference tolerance",
               "Differences above this amount require manager approval.", _per_currency, None, None,
               "BR-CSH-002, FR-CSH-008", "Accountant", "Every non-zero difference requires approval."),
    SettingDef("cash.transfer_threshold", "POLICY", "Cash transfer approval threshold",
               "Transfers above this amount require approval.", _per_currency, None, None, "FR-CSH-005", "Business Owner",
               "Every transfer requires approval."),
    SettingDef("expense.categories", "POLICY", "Operating expense categories",
               'Petty-cash expense types, e.g. [{"code": "UTILITIES", "name": "Electricity and water"}, '
               '{"code": "SUPPLIES", "name": "Office supplies"}].', _expense_categories, None, None, "FR-CSH-006",
               "Business Owner, Accountant", "Operating expenses cannot be recorded."),
    SettingDef("expense.approval_threshold", "POLICY", "Expense amount paid without approval",
               "Expenses above this amount need manager approval before cash leaves the drawer.", _per_currency, None,
               None, "FR-CSH-006", "Business Owner, Accountant", "Every expense requires approval."),
    SettingDef("cash.opening_confirmation_required", "POLICY", "Second-user confirmation of the opening float",
               "A different user must count and confirm the float before the session can post transactions.", _bool,
               False, "SRS FR-CSH-001: 'if configured' — off until the business owner decides", "FR-CSH-001", "Business Owner"),
    SettingDef("cash.blind_count", "POLICY", "Blind cash count at closing",
               "Cashier enters the count before seeing the expected balance.", _bool, False,
               "Option disabled until confirmed", "FR-CSH-007", "Accountant"),
    SettingDef("sod.cashier_cannot_release", "POLICY", "Cashier who posted redemption may not release items",
               "BR-AUT-003 segregation of duties.", _bool, True, "SRS proposed default (on)", "BR-AUT-003", "Business Owner"),
    SettingDef("sod.single_employee_override_allowed", "POLICY", "Single on-duty employee override allowed",
               "Allows BR-AUT-003 override with recorded reason.", _bool, False, "Off until approved", "BR-AUT-003",
               "Business Owner"),
    SettingDef("release.representative_allowed", "POLICY", "Release to authorised representative allowed",
               "Requires a recorded authorisation document.", _bool, None, None, "BR-REL-002", "Business Owner, Legal Adviser",
               "Release only to the customer."),
    SettingDef("release.lost_ticket_requires_approval", "POLICY", "Lost-ticket release requires approval",
               "FR-RED-004 AC2.", _bool, None, None, "FR-RED-004", "Business Owner",
               "Lost-ticket releases require an approved exception."),
    SettingDef("privacy.retention", "POLICY", "Data retention periods",
               "Customers whose contracts are all closed, with no credit and no activity for this many years, are "
               "anonymised by an owner-approved retention run; outgoing message text is cleared after the given days. "
               "Contracts, ledger, payments, custody records, issued documents and the audit trail are always kept.",
               _retention, None, None, "NFR-PRIV-004, OQ-18", "Business Owner, Legal Adviser, Accountant",
               "Retention runs are disabled; no customer data is anonymised or removed."),
    SettingDef("notify.customer_reminders", "POLICY", "Customer maturity reminders (SMS/email)",
               "Reminders before maturity and on the maturity date, e.g. {\"days_before\": [3], \"at_maturity\": true, "
               "\"channels\": [\"SMS\", \"EMAIL\"]}. Only customers who consented on that contact are messaged; for the "
               "others staff get a call task.", _reminders, None, None, "FR-MAT-003, OQ-21", "Business Owner, Legal Adviser",
               "No customer is messaged; staff get in-app maturity tasks only."),
    SettingDef("forfeiture.policy", "POLICY", "Forfeiture eligibility policy",
               "Days after grace end, required notices, waiting period, recent-payment exclusion, legal check.",
               _forfeiture, None, None, "BR-FOR-001/002, FR-CFG-011, OQ-05", "Business Owner, Legal Adviser",
               "Forfeiture is disabled."),
    SettingDef("disposal.methods", "POLICY", "Permitted disposal methods", "OQ-19.", _subset(DISPOSAL_METHODS, 1), None,
               None, "BR-DSP-001, OQ-19", "Business Owner, Legal Adviser", "Disposal requests are refused."),
    SettingDef("disposal.surplus_handling", "POLICY", "Disposal surplus handling", "OQ-19.", _surplus, None, None,
               "BR-DSP-002, OQ-19", "Legal Adviser, Accountant",
               "Surplus is recorded as PENDING_POLICY and flagged in RPT-11."),
]}


def _current(db: Session, key: str, branch_id=None) -> Setting | None:
    return db.execute(select(Setting).where(Setting.key == key, Setting.status == "ACTIVE")
                      .order_by(Setting.version.desc()).limit(1)).scalar_one_or_none()


def get(db: Session, key: str, default: Any = None) -> Any:
    row = _current(db, key)
    return default if row is None else row.value


def require(db: Session, key: str) -> Any:
    row = _current(db, key)
    if row is None:
        d = CATALOGUE[key]
        raise rule("POLICY_NOT_CONFIGURED",
                   f"Policy '{d.label}' ({key}) has not been configured and approved. {d.unconfigured_behaviour}",
                   setting_key=key)
    return row.value


def per_currency(db: Session, key: str, currency: str) -> Decimal | None:
    v = get(db, key)
    if not v or currency not in v:
        return None
    return Decimal(v[currency])


def describe(db: Session) -> list[dict]:
    out = []
    for key, d in CATALOGUE.items():
        cur = _current(db, key)
        pending = db.execute(select(Setting).where(Setting.key == key, Setting.status == "PENDING_APPROVAL")
                             .order_by(Setting.version.desc()).limit(1)).scalar_one_or_none()
        approved = cur is not None and cur.approved_by is not None
        out.append({
            "key": key, "classification": d.classification, "label": d.label, "description": d.description,
            "srs": d.srs, "approver": d.approver, "unconfigured_behaviour": d.unconfigured_behaviour,
            "status": "ACTIVE" if cur else "UNCONFIGURED", "value": cur.value if cur else None,
            "version": cur.version if cur else None, "seed_note": d.seed_note if cur and not approved else None,
            "business_approved": approved if d.classification == "POLICY" else None,
            "legal_review_reference": cur.legal_review_reference if cur else None,
            "pending": {"version": pending.version, "value": pending.value, "approval_request_id": str(pending.approval_request_id)} if pending else None,
        })
    return out


def _next_version(db: Session, key: str) -> int:
    return (db.execute(select(func.max(Setting.version)).where(Setting.key == key)).scalar() or 0) + 1


def propose(db: Session, actor: Actor, key: str, value: Any, reason: str, legal_review_reference: str | None = None):
    """Create a new version. TECHNICAL → active immediately; POLICY → pending approval request."""
    from app.services import approvals
    d = CATALOGUE.get(key)
    if d is None:
        raise ApiError(404, "NOT_FOUND", f"Unknown setting {key}")
    if d.classification == "TECHNICAL" and not actor.can("settings.manage"):
        raise ApiError(403, "PERMISSION_DENIED", "Technical settings require settings.manage")
    if d.classification == "POLICY" and not actor.can("policy.manage"):
        raise ApiError(403, "PERMISSION_DENIED", "Business policy changes require policy.manage")
    try:
        clean = d.validator(value)
    except (ValueError, TypeError) as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"{d.label}: {exc}", errors=[{"field": "value", "message": str(exc)}])
    if not reason or len(reason.strip()) < 3:
        raise ApiError(422, "VALIDATION_ERROR", "A reason is required for configuration changes")
    if d.classification == "TECHNICAL":
        return activate_version(db, actor, key, clean, reason, legal_review_reference, approval=None)
    if db.execute(select(Setting).where(Setting.key == key, Setting.status == "PENDING_APPROVAL")).first():
        raise ApiError(409, "INVALID_STATE", "A change to this policy is already awaiting approval")
    row = Setting(key=key, value=clean, version=_next_version(db, key), status="PENDING_APPROVAL",
                  legal_review_reference=legal_review_reference, change_reason=reason, created_by=actor.user_id)
    db.add(row)
    db.flush()
    current = get(db, key)
    req = approvals.create(db, actor, "POLICY_CHANGE", "setting", row.id, f"Change policy {d.label}", reason,
                           payload={"key": key, "before": current, "after": clean, "version": row.version})
    row.approval_request_id = req.id
    audit(db, actor, "settings.propose", entity_type="setting", entity_id=row.id, before={"value": current},
          after={"value": clean, "version": row.version}, reason=reason, approval_request_id=req.id)
    return row


def activate_version(db: Session, actor: Actor, key: str, value: Any, reason: str, legal_ref: str | None,
                     approval=None, row: Setting | None = None) -> Setting:
    if key in ("business.timezone", "business.date_cutoff"):
        from app.core import deps
        deps._tz_cache["tz"] = None          # the next request recomputes the business date with the new value
    prev = _current(db, key)
    if prev:
        prev.status = "RETIRED"
    if row is None:
        row = Setting(key=key, value=value, version=_next_version(db, key), created_by=actor.user_id,
                      change_reason=reason, legal_review_reference=legal_ref)
        db.add(row)
    row.status = "ACTIVE"
    row.effective_from = actor.business_date
    if approval is not None:
        row.approved_by, row.approved_at, row.approval_request_id = actor.user_id, datetime.now(timezone.utc), approval.id
    db.flush()
    audit(db, actor, "settings.activate", entity_type="setting", entity_id=row.id,
          before={"value": prev.value if prev else None, "version": prev.version if prev else None},
          after={"key": key, "value": row.value, "version": row.version}, reason=reason,
          approval_request_id=approval.id if approval else None)
    return row


def business_timezone(db: Session) -> ZoneInfo:
    return ZoneInfo(get(db, "business.timezone", "Asia/Phnom_Penh"))


def business_date_at(moment: datetime, tz: ZoneInfo, cutoff: str | None):
    """FR-CFG-007: the calendar date in the shop time zone, moved to the next day at or after the cut-off."""
    local = moment.astimezone(tz)
    if cutoff and local.time() >= dtime.fromisoformat(cutoff):
        return local.date() + timedelta(days=1)
    return local.date()


def business_date(db: Session):
    return business_date_at(datetime.now(timezone.utc), business_timezone(db), get(db, "business.date_cutoff"))


def seed(db: Session) -> None:
    """Insert seed rows: seeded values as ACTIVE (version 1, not business-approved), others UNCONFIGURED marker."""
    for key, d in CATALOGUE.items():
        if db.execute(select(Setting.id).where(Setting.key == key)).first():
            continue
        if d.seed is None:
            db.add(Setting(key=key, value=None, version=0, status="UNCONFIGURED", change_reason="Seed: awaiting policy"))
        else:
            db.add(Setting(key=key, value=d.seed, version=1, status="ACTIVE", change_reason=f"Seed: {d.seed_note or 'default'}"))


def _exec_policy(db: Session, actor: Actor, req) -> dict:
    row = db.get(Setting, req.entity_id)
    if row is None or row.status != "PENDING_APPROVAL":
        raise ApiError(409, "INVALID_STATE", "Setting version is no longer pending")
    activate_version(db, actor, row.key, row.value, req.reason, row.legal_review_reference, approval=req, row=row)
    return {"key": row.key, "version": row.version}


def _reject_policy(db: Session, actor: Actor, req) -> dict:
    row = db.get(Setting, req.entity_id)
    if row is not None and row.status == "PENDING_APPROVAL":
        row.status = "REJECTED"
    return {}


def _register():
    from app.services import approvals
    approvals.register("POLICY_CHANGE:setting", _exec_policy, _reject_policy)


_register()
