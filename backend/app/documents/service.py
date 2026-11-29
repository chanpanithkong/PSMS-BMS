"""Document register and generators (FR-DOC-001…007, FR-CTR-009, FR-PAY-005, FR-REN-005, FR-RED-006).

All amounts are read from posted ledger records or the calculation engine; templates never compute money.
Generated files are immutable; reprints create a new register entry marked COPY (FR-CTR-009 AC1).
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, not_found
from app.core.i18n import tr
from app.core.money import quantum
from app.core.numbering import next_number
from app.documents import placeholders
from app.documents.render import barcode_svg, render_html, render_pdf
from app.models.auth import Branch, User
from app.models.config import DocumentTemplate
from app.models.contracts import (ContractRenewal, ContractTerms, CustomerNotice, DisposalProceeds, ItemDisposal,
                                  ItemRelease, PawnContract, Payment, PaymentAllocation, Refund)
from app.models.customers import Customer, StoredFile
from app.models.items import PawnItem
from app.models.system import DocumentRecord
from app.services import customers as customers_svc
from app.services import files as files_svc

COMPONENT_LABEL = {"FEE": "Fees", "OVERDUE": "Overdue charges", "INTEREST": "Interest", "PRINCIPAL": "Principal",
                   "CASH_ROUNDING": "Cash rounding", "CREDIT": "Customer credit"}


def _template(db: Session, doc_type: str, language: str) -> DocumentTemplate | None:
    return db.execute(select(DocumentTemplate).where(DocumentTemplate.doc_type == doc_type,
                                                     DocumentTemplate.language == language,
                                                     DocumentTemplate.status == "ACTIVE")).scalar_one_or_none() or \
        db.execute(select(DocumentTemplate).where(DocumentTemplate.doc_type == doc_type, DocumentTemplate.language == "en",
                                                  DocumentTemplate.status == "ACTIVE")).scalar_one_or_none()


def _branch(db: Session, branch_id, language: str = "en") -> dict:
    b = db.get(Branch, branch_id)
    name = b.name_km if language == "km" and b.name_km else b.name_en
    return {"name": name, "address": b.address, "phone": b.phone, "code": b.code}


def document_language(db: Session, contract_id=None) -> str:
    """Documents follow the customer's preferred language (FR-DOC-010); English when unknown."""
    c = db.get(PawnContract, contract_id) if contract_id else None
    cust = db.get(Customer, c.customer_id) if c else None
    return cust.preferred_language if cust and cust.preferred_language in ("en", "km") else "en"


def _localise(sections: list, signatures: list | None, lang: str) -> tuple[list, list | None]:
    """Headings, labels, table headers and signature captions in the document language; values stay as recorded."""
    if lang == "en":
        return sections, signatures
    out = []
    for sec in sections:
        sec = dict(sec)
        if sec.get("title"):
            sec["title"] = tr(sec["title"], lang)
        if sec.get("kv"):
            sec["kv"] = [(tr(k, lang), tr(v, lang) if v in ("Yes", "No", "Yes — approved", "Not recorded") else v) for k, v in sec["kv"]]
        if sec.get("table"):
            tbl = dict(sec["table"])
            tbl["headers"] = [tr(h, lang) for h in tbl.get("headers", [])]
            if tbl.get("total"):
                tbl["total"] = [tr(c, lang) if c == "Total" else c for c in tbl["total"]]
            tbl["rows"] = [[tr(c, lang) if isinstance(c, str) and c in COMPONENT_LABEL.values() else c for c in r] for r in tbl.get("rows", [])]
            sec["table"] = tbl
        if sec.get("text"):
            sec["text"] = tr(sec["text"], lang)
        if sec.get("lines"):
            sec["lines"] = [tr(x, lang) for x in sec["lines"]]
        out.append(sec)
    return out, [tr(x, lang) for x in signatures] if signatures else signatures


def _logo(db: Session, tpl: DocumentTemplate) -> str | None:
    """The template logo as a data URI (only sniffed PNG/JPEG files are ever stored as logos)."""
    import base64
    if not tpl.logo_file_id:
        return None
    f = db.get(StoredFile, tpl.logo_file_id)
    return f"data:{f.content_type};base64,{base64.b64encode(files_svc.read(f)).decode()}"


def _values(db: Session, branch: dict, number: str, business_date, contract_id) -> dict:
    v = {"branch_name": branch["name"], "branch_address": branch["address"], "branch_phone": branch["phone"],
         "document_number": number, "document_date": business_date.isoformat() if business_date else None}
    c = db.get(PawnContract, contract_id) if contract_id else None
    if c is not None:
        cust = db.get(Customer, c.customer_id)
        t = db.get(ContractTerms, c.current_terms_id) if c.current_terms_id else None
        v.update(contract_number=c.contract_number, ticket_number=c.ticket_number, customer_name=cust.full_name_en,
                 principal=_m(t.principal_at_start, c.currency) if t else None,
                 maturity_date=c.maturity_date.isoformat() if c.maturity_date else None,
                 grace_end_date=c.grace_end_date.isoformat() if c.grace_end_date else None)
    return v


def layout(db: Session, tpl: DocumentTemplate, *, branch: dict, number: str, values: dict, title: str | None,
           sections: list, signatures: list | None, barcode: str | None, language: str, page_size: str,
           stamp: str | None, illustrative: bool) -> str:
    sections, signatures = _localise(sections, signatures, language)
    L = {k: tr(k, language) for k in ("No.", "Template", "Terms", "COPY", "SPECIMEN", "ILLUSTRATIVE PRODUCT — terms have not been approved by the business owner. Not for operational use.")}
    L["owner_terms"] = tr(f"Owner-supplied terms · {tpl.doc_type} template version {tpl.version} ({tpl.language})", language)
    L["page"] = "ទំព័រ " if language == "km" else "Page "
    L["of"] = " នៃ " if language == "km" else " of "
    return render_html("document.html", title=tr(title or tpl.title, language), language=language, branch=branch, L=L,
                       stamp_text=tr(stamp, language) if stamp else None,
                       document_number=number, generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                       template_version=tpl.version, doc_type=tpl.doc_type, sections=sections, signatures=signatures,
                       barcode=barcode_svg(barcode).decode() if barcode else None,
                       legal_text=placeholders.fill(tpl.legal_text, values),
                       footer_text=placeholders.fill(tpl.footer_text, values), logo=_logo(db, tpl),
                       page_size=page_size, stamp=stamp, illustrative=illustrative, tr=lambda x: tr(x, language))


SPECIMEN = {"contract_number": "PC-01-SPECIMEN", "ticket_number": "PT-01-SPECIMEN", "customer_name": "Specimen Customer",
            "principal": "500.00 USD", "maturity_date": "2027-03-31", "grace_end_date": "2027-04-07"}


def preview(db: Session, actor: Actor, tpl: DocumentTemplate) -> str:
    """FR-DOC-001: the template version laid out with specimen data, stamped SPECIMEN. Nothing is numbered, stored
    or registered."""
    branch = _branch(db, actor.branch_id, tpl.language)
    values = {**_values(db, branch, "SPECIMEN", actor.business_date, None), **SPECIMEN}
    sections = [{"title": "Specimen details", "kv": [("Contract", SPECIMEN["contract_number"]),
                                                     ("Customer", SPECIMEN["customer_name"]),
                                                     ("Principal", SPECIMEN["principal"]),
                                                     ("Maturity", SPECIMEN["maturity_date"])]},
                {"title": "Specimen items", "table": {"headers": ["Item no.", "Description", "Collateral value"],
                                                      "rows": [["IT-SPECIMEN-1", "Gold chain 24k, 12.5 g", "700.00 USD"]],
                                                      "numeric": [2]}}]
    return layout(db, tpl, branch=branch, number="SPECIMEN", values=values, title=None, sections=sections,
                  signatures=["Customer", "Staff"], barcode=None, language=tpl.language, page_size="A4",
                  stamp="SPECIMEN", illustrative=False)


def _m(v, cur) -> str:
    from decimal import Decimal
    return f"{Decimal(v).quantize(quantum(cur)):,} {cur}"


def _items_table(db: Session, contract_id) -> dict:
    from app.services import contracts as contracts_svc
    rows = [[it.item_number, it.description, it.serial_number or "—", it.condition_grade, _m(ci.assessed_value_at_pledge, it.currency)]
            for ci, it in contracts_svc.contract_items(db, contract_id)]
    return {"headers": ["Item no.", "Description", "Serial", "Condition", "Collateral value"], "rows": rows, "numeric": [4]}


def generate(db: Session, actor: Actor, doc_type: str, *, branch_id, contract_id=None, entity_type=None, entity_id=None,
             title: str | None = None, sections: list, signatures: list | None = None, barcode: str | None = None,
             snapshot: dict, language: str | None = None, page_size: str = "A4", stamp: str | None = None,
             illustrative: bool = False, original: DocumentRecord | None = None) -> DocumentRecord:
    if language is None:
        language = original.language if original is not None else document_language(db, contract_id)
    tpl = _template(db, doc_type, language)
    if tpl is None:
        raise ApiError(422, "BUSINESS_RULE_VIOLATION", f"No active template for {doc_type}", rule_id="FR-DOC-001")
    number = next_number(db, branch_id, "document", actor.business_date or datetime.now(timezone.utc).date())
    branch = _branch(db, branch_id, language)
    html = layout(db, tpl, branch=branch, number=number,
                  values=_values(db, branch, number, actor.business_date, contract_id), title=title, sections=sections,
                  signatures=signatures, barcode=barcode, language=language, page_size=page_size, stamp=stamp,
                  illustrative=illustrative)
    pdf = render_pdf(html)
    f = files_svc.store_generated(db, actor, pdf, f"{doc_type.lower()}-{number}.pdf", branch_id=branch_id)
    rec = DocumentRecord(branch_id=branch_id, document_number=number, doc_type=doc_type, contract_id=contract_id,
                         entity_type=entity_type, entity_id=entity_id, template_id=tpl.id, template_version=tpl.version,
                         language=language, file_id=f.id, sha256=f.sha256, data_snapshot=snapshot,
                         generated_by=actor.user_id, is_reprint=original is not None, original_id=original.id if original else None)
    db.add(rec)
    db.flush()
    audit(db, actor, "document.reprint" if original else "document.generate", entity_type="document", entity_id=rec.id,
          contract_id=contract_id, after={"type": doc_type, "number": number, "sha256": f.sha256})
    return rec


# ------------------------------------------------------------------------------------------------ builders


def contract_docs(db: Session, actor: Actor, contract_id: uuid.UUID, reprint_of: dict | None = None) -> list[DocumentRecord]:
    c = db.get(PawnContract, contract_id)
    t = db.get(ContractTerms, c.current_terms_id)
    cust = db.get(Customer, c.customer_id)
    cur = c.currency
    p = t.params
    fees = [[f["fee_code"], f["name"], f["calc_type"], f["value"], "Deducted" if f["deduct_from_disbursement"] else "Collected"]
            for f in p.get("fees", []) if f["trigger"] == "ORIGINATION"]
    terms_kv = [("Principal", _m(t.principal_at_start, cur)), ("Interest method", f"{t.interest_method} — rate {t.rate} {t.rate_unit}"),
                ("Day-count basis", p.get("day_count_basis") or "—"), ("Minimum charge", f"{p['min_charge_days']} day(s)"),
                ("Term", f"{p['term_length']} {p['term_unit'].lower()}"), ("Start date", t.start_date.isoformat()),
                ("Maturity date", t.maturity_date.isoformat()), ("Grace period ends", t.grace_end_date.isoformat()),
                ("Overdue rule", (p.get("overdue_rule") or {}).get("type", "NONE")),
                ("Early redemption", p["early_redemption_rule"]), ("Payment allocation order", " → ".join(p["allocation_order"])),
                ("Net amount disbursed", _m(c.net_disbursed, cur)), ("Disbursement method", c.disbursement_method),
                ("Terms version / product", f"v{t.version_no} · {t.product_code} v{t.product_version}"),
                ("Legal review reference", p.get("legal_review_reference") or "Not recorded")]
    cust_kv = [("Customer", f"{cust.full_name_en} ({cust.customer_number})"),
               ("Phone", customers_svc.primary_phone(db, cust.id) or "—"), ("Address", cust.address or "—")]
    snap = {"contract_number": c.contract_number, "ticket_number": c.ticket_number, "principal": str(t.principal_at_start),
            "net_disbursed": str(c.net_disbursed), "maturity": t.maturity_date.isoformat(), "terms_version": t.version_no}
    illus = bool(p.get("is_illustrative"))
    kw = dict(branch_id=c.branch_id, contract_id=c.id, entity_type="contract", entity_id=c.id, snapshot=snap,
              illustrative=illus, stamp="COPY" if reprint_of else None)
    out = []
    types = [reprint_of["doc_type"]] if reprint_of else ["CONTRACT", "TICKET", "LOAN_RECEIPT"]
    for dt in types:
        orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
        if dt == "CONTRACT":
            out.append(generate(db, actor, "CONTRACT", title=f"Pawn Contract {c.contract_number}",
                                sections=[{"title": "Parties", "kv": cust_kv}, {"title": "Pledged items", "table": _items_table(db, c.id)},
                                          {"title": "Loan terms", "kv": terms_kv},
                                          {"title": "Origination fees", "table": {"headers": ["Code", "Fee", "Type", "Value", "Treatment"],
                                                                                  "rows": fees, "numeric": [3]}} if fees else {}],
                                signatures=["Customer signature", "Loan officer", "Cashier"], original=orig, **kw))
        elif dt == "TICKET":
            out.append(generate(db, actor, "TICKET", title=f"Pawn Ticket {c.ticket_number}", barcode=c.ticket_number,
                                page_size="A5", sections=[{"kv": [("Ticket", c.ticket_number), ("Contract", c.contract_number),
                                                                  ("Customer", cust.full_name_en), ("Principal", _m(t.principal_at_start, cur)),
                                                                  ("Maturity", t.maturity_date.isoformat()),
                                                                  ("Grace ends", t.grace_end_date.isoformat())]},
                                                          {"title": "Items", "table": _items_table(db, c.id)},
                                                          {"text": "Present this ticket and your identification to redeem."}],
                                original=orig, **kw))
        elif dt == "LOAN_RECEIPT":
            out.append(generate(db, actor, "LOAN_RECEIPT", title=f"Loan Disbursement {c.contract_number}", page_size="A5",
                                sections=[{"kv": [("Contract", c.contract_number), ("Customer", cust.full_name_en),
                                                  ("Principal", _m(t.principal_at_start, cur)), ("Net disbursed", _m(c.net_disbursed, cur)),
                                                  ("Method", c.disbursement_method), ("Reference", c.disbursement_reference or "—"),
                                                  ("Disbursed by", db.get(User, c.activated_by).display_name)]}],
                                signatures=["Received by customer", "Cashier"], original=orig, **kw))
    return out


def payment_doc(db: Session, actor: Actor, payment_id: uuid.UUID, reprint_of: dict | None = None) -> DocumentRecord:
    p = db.get(Payment, payment_id)
    c = db.get(PawnContract, p.contract_id)
    cust = db.get(Customer, c.customer_id)
    cur = p.currency
    allocs = db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_id == p.id)).scalars().all()
    rows = [[COMPONENT_LABEL.get(a.component, a.component), _m(a.amount, cur)] for a in allocs]
    bal = p.balances_after or {}
    remaining = [[COMPONENT_LABEL[k], _m(v, cur)] for k, v in bal.items() if k in COMPONENT_LABEL]
    doc_type = "PAYMENT_RECEIPT"   # redemption receipts listing released items are issued at release (FR-RED-006)
    stamp = "CANCELLED" if p.status == "REVERSED" else ("COPY" if reprint_of else None)
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    return generate(db, actor, doc_type, title=f"Payment Receipt {p.receipt_number}", page_size="A5", stamp=stamp,
                    branch_id=c.branch_id, contract_id=c.id, entity_type="payment", entity_id=p.id, original=orig,
                    sections=[{"kv": [("Receipt", p.receipt_number), ("Contract / ticket", f"{c.contract_number} / {c.ticket_number}"),
                                      ("Customer", cust.full_name_en), ("Date", p.received_at.strftime("%Y-%m-%d %H:%M")),
                                      ("Business date", p.business_date.isoformat()), ("Type", p.payment_type.title()),
                                      ("Amount", _m(p.amount, cur)), ("Method", p.method), ("Reference", p.external_reference or "—"),
                                      ("Interest paid to", p.interest_paid_to_after.isoformat() if p.interest_paid_to_after else "—"),
                                      ("Cashier", db.get(User, p.recorded_by).display_name)]},
                              {"title": "Allocation", "table": {"headers": ["Component", "Amount"], "rows": rows, "numeric": [1],
                                                                "total": ["Total", _m(p.amount, cur)]}},
                              {"title": "Remaining balance", "table": {"headers": ["Component", "Outstanding"],
                                                                       "rows": remaining, "numeric": [1]}}],
                    snapshot={"receipt_number": p.receipt_number, "amount": str(p.amount),
                              "allocations": {a.component: str(a.amount) for a in allocs}, "status": p.status})


def renewal_doc(db: Session, actor: Actor, renewal_id: uuid.UUID, reprint_of: dict | None = None) -> DocumentRecord:
    r = db.get(ContractRenewal, renewal_id)
    c = db.get(PawnContract, r.contract_id)
    t = db.get(ContractTerms, r.new_terms_id)
    cust = db.get(Customer, c.customer_id)
    cur = c.currency
    p = db.get(Payment, r.payment_id) if r.payment_id else None
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    return generate(db, actor, "RENEWAL", title=f"Renewal Agreement {r.ticket_number}", barcode=r.ticket_number,
                    branch_id=c.branch_id, contract_id=c.id, entity_type="renewal", entity_id=r.id, original=orig,
                    stamp="COPY" if reprint_of else None, illustrative=bool(t.params.get("is_illustrative")),
                    sections=[{"kv": [("Contract", c.contract_number), ("Ticket (renewal suffix)", r.ticket_number),
                                      ("Original ticket", r.ticket_number.rsplit("-R", 1)[0]), ("Customer", cust.full_name_en),
                                      ("Renewal number", r.renewal_no), ("Renewal date", r.renewal_date.isoformat()),
                                      ("Previous maturity", r.previous_maturity.isoformat()), ("New maturity", r.new_maturity.isoformat()),
                                      ("New grace end", t.grace_end_date.isoformat()), ("Amount paid", _m(r.amount_paid, cur)),
                                      ("Principal reduction", _m(r.principal_reduction, cur)),
                                      ("Capitalised interest", _m(r.capitalised_interest, cur)),
                                      ("Principal for new term", _m(t.principal_at_start, cur)),
                                      ("Receipt", p.receipt_number if p else "—"), ("Terms version", t.version_no)]},
                              {"title": "Items", "table": _items_table(db, c.id)}],
                    signatures=["Customer signature", "Cashier"],
                    snapshot={"renewal_no": r.renewal_no, "new_maturity": r.new_maturity.isoformat(),
                              "amount_paid": str(r.amount_paid)})


def release_doc(db: Session, actor: Actor, release_id: uuid.UUID, reprint_of: dict | None = None) -> DocumentRecord:
    rel = db.get(ItemRelease, release_id)
    c = db.get(PawnContract, rel.contract_id)
    cust = db.get(Customer, c.customer_id)
    cur = c.currency
    pay = db.get(Payment, c.redemption_payment_id) if c.redemption_payment_id else None
    sections = [{"kv": [("Release", rel.release_number), ("Contract / ticket", f"{c.contract_number} / {c.ticket_number}"),
                        ("Customer", cust.full_name_en), ("Released to", rel.recipient_name),
                        ("Recipient ID", f"{rel.recipient_id_type} ••••{rel.recipient_id_ref[-4:]}"),
                        ("Representative", "Yes" if rel.is_representative else "No"),
                        ("Exception release", "Yes — approved" if rel.is_exception else "No"),
                        ("Released by", db.get(User, rel.released_by).display_name),
                        ("Released at", rel.released_at.strftime("%Y-%m-%d %H:%M")), ("Condition note", rel.condition_note or "—")]},
                {"title": "Items released", "table": _items_table(db, c.id)}]
    if pay:
        allocs = db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_id == pay.id)).scalars().all()
        sections.append({"title": f"Final payment {pay.receipt_number}",
                         "table": {"headers": ["Component", "Amount"], "numeric": [1],
                                   "rows": [[COMPONENT_LABEL.get(a.component, a.component), _m(a.amount, cur)] for a in allocs],
                                   "total": ["Total", _m(pay.amount, cur)]}})
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    return generate(db, actor, "REDEMPTION_RECEIPT", title=f"Redemption Receipt {rel.release_number}", sections=sections,
                    signatures=["Customer acknowledgement", "Custodian"], branch_id=c.branch_id, contract_id=c.id,
                    entity_type="release", entity_id=rel.id, original=orig, stamp="COPY" if reprint_of else None,
                    snapshot={"release_number": rel.release_number, "items": [r[0] for r in _items_table(db, c.id)["rows"]]})


def notice_doc(db: Session, actor: Actor, notice_id: uuid.UUID, language: str | None = None, reprint_of: dict | None = None) -> DocumentRecord:
    from app.services import contracts as contracts_svc
    n = db.get(CustomerNotice, notice_id)
    c = db.get(PawnContract, n.contract_id)
    cust = db.get(Customer, c.customer_id)
    q = contracts_svc.quote(db, actor, c.id)
    titles = {"MATURITY": "Maturity Notice", "OVERDUE": "Overdue Notice", "FINAL_PRE_FORFEITURE": "Final Notice Before Forfeiture Review",
              "OTHER": "Customer Notice"}
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    rec = generate(db, actor, "NOTICE", title=f"{titles[n.notice_type]} {n.notice_number}", language=language,
                   branch_id=c.branch_id, contract_id=c.id, entity_type="notice", entity_id=n.id, original=orig,
                   stamp="COPY" if reprint_of else None,
                   sections=[{"kv": [("To", cust.full_name_en), ("Address", cust.address or "—"),
                                     ("Contract / ticket", f"{c.contract_number} / {c.ticket_number}"),
                                     ("Maturity date", q["maturity_date"]), ("Grace period ends", q["grace_end_date"]),
                                     ("Amount payable as of " + q["as_of"], f"{q['total']} {c.currency}"),
                                     ("Delivery method", n.delivery_method)]},
                             {"title": "Amount breakdown", "lines": q["explanation"]},
                             {"text": "Please contact the shop to redeem or renew your contract."}],
                   snapshot={"notice_number": n.notice_number, "type": n.notice_type, "payoff": q["total"], "as_of": q["as_of"]})
    if not reprint_of:
        n.document_record_id = rec.id
    return rec


def disposal_doc(db: Session, actor: Actor, disposal_id: uuid.UUID, reprint_of: dict | None = None) -> DocumentRecord:
    d = db.get(ItemDisposal, disposal_id)
    pr = db.execute(select(DisposalProceeds).where(DisposalProceeds.item_disposal_id == d.id)).scalar_one()
    it = db.get(PawnItem, d.item_id)
    cur = pr.currency
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    return generate(db, actor, "DISPOSAL_RECEIPT", title=f"Disposal {d.disposal_number}", branch_id=it.branch_id,
                    entity_type="disposal", entity_id=d.id, original=orig, stamp="COPY" if reprint_of else None,
                    sections=[{"kv": [("Item", f"{it.item_number} — {it.description}"), ("Method", d.method),
                                      ("Date", d.disposed_at.isoformat()), ("Buyer", (d.buyer_details or {}).get("name", "—")),
                                      ("Sale price", _m(d.sale_price, cur)), ("Costs", _m(d.costs, cur)),
                                      ("Proceeds", _m(pr.amount, cur)), ("Outstanding at forfeiture (apportioned)", _m(pr.outstanding_apportioned, cur)),
                                      ("Surplus / deficit", _m(pr.surplus_deficit, cur)), ("Surplus handling", pr.surplus_handling),
                                      ("Receipt", pr.receipt_number), ("Method of proceeds", pr.method)]}],
                    snapshot={"disposal_number": d.disposal_number, "proceeds": str(pr.amount), "surplus": str(pr.surplus_deficit)})


def refund_doc(db: Session, actor: Actor, refund_id: uuid.UUID, reprint_of: dict | None = None) -> DocumentRecord:
    r = db.get(Refund, refund_id)
    c = db.get(PawnContract, r.contract_id)
    cust = db.get(Customer, r.customer_id)
    orig = db.get(DocumentRecord, uuid.UUID(reprint_of["id"])) if reprint_of else None
    return generate(db, actor, "REFUND_RECEIPT", title=f"Refund {r.refund_number}", page_size="A5", branch_id=r.branch_id,
                    contract_id=c.id, entity_type="refund", entity_id=r.id, original=orig, stamp="COPY" if reprint_of else None,
                    sections=[{"kv": [("Refund", r.refund_number), ("Contract", c.contract_number), ("Customer", cust.full_name_en),
                                      ("Amount", _m(r.amount, r.currency)), ("Method", r.method), ("Reference", r.reference or "—"),
                                      ("Reason", r.reason)]}],
                    signatures=["Received by customer", "Cashier"], snapshot={"refund_number": r.refund_number, "amount": str(r.amount)})


def statement_doc(db: Session, actor: Actor, contract_id: uuid.UUID) -> DocumentRecord:
    """Contract statement generated on demand from the ledger and engine quote."""
    from app.services import contracts as contracts_svc
    c = contracts_svc.get(db, actor, contract_id)
    cust = db.get(Customer, c.customer_id)
    lv = contracts_svc.ledger_view(db, actor, c.id)
    cur = c.currency
    sections = [{"kv": [("Contract", c.contract_number), ("Customer", cust.full_name_en), ("Status", c.status)]},
                {"title": "Charges", "table": {"headers": ["Date", "Component", "Period", "Status", "Amount"], "numeric": [4],
                                               "rows": [[x["business_date"], x["component"], f"{x['period_from'] or ''} – {x['period_to'] or ''}",
                                                         x["status"], _m(x["amount"], cur)] for x in lv["charges"]]}},
                {"title": "Payments", "table": {"headers": ["Date", "Receipt", "Type", "Status", "Amount"], "numeric": [4],
                                                "rows": [[x["business_date"], x["receipt_number"], x["payment_type"], x["status"],
                                                          _m(x["amount"], cur)] for x in lv["payments"]]}},
                {"title": "Balances", "table": {"headers": ["Component", "Outstanding"], "numeric": [1],
                                                "rows": [[COMPONENT_LABEL.get(k, k), _m(v, cur)] for k, v in lv["balances"].items()]}}]
    if c.status in ("ACTIVE", "FORFEITURE_REVIEW"):
        q = contracts_svc.quote(db, actor, c.id)
        sections.append({"title": f"Payoff as of {q['as_of']}: {q['total']} {cur}", "lines": q["explanation"]})
    return generate(db, actor, "STATEMENT", title=f"Contract Statement {c.contract_number}", sections=sections,
                    branch_id=c.branch_id, contract_id=c.id, entity_type="contract", entity_id=c.id,
                    snapshot={"balances": lv["balances"]})


BUILDERS = {
    "documents.contract": lambda db, a, p: contract_docs(db, a, uuid.UUID(p["contract_id"])),
    "documents.payment": lambda db, a, p: payment_doc(db, a, uuid.UUID(p["payment_id"])),
    "documents.renewal": lambda db, a, p: renewal_doc(db, a, uuid.UUID(p["renewal_id"])),
    "documents.release": lambda db, a, p: release_doc(db, a, uuid.UUID(p["release_id"])),
    "documents.notice": lambda db, a, p: notice_doc(db, a, uuid.UUID(p["notice_id"]), p.get("language")),
    "documents.disposal": lambda db, a, p: disposal_doc(db, a, uuid.UUID(p["disposal_id"])),
    "documents.refund": lambda db, a, p: refund_doc(db, a, uuid.UUID(p["refund_id"])),
}

REPRINT = {
    "CONTRACT": lambda db, a, rec: contract_docs(db, a, rec.entity_id, {"doc_type": "CONTRACT", "id": str(rec.id)})[0],
    "TICKET": lambda db, a, rec: contract_docs(db, a, rec.entity_id, {"doc_type": "TICKET", "id": str(rec.id)})[0],
    "LOAN_RECEIPT": lambda db, a, rec: contract_docs(db, a, rec.entity_id, {"doc_type": "LOAN_RECEIPT", "id": str(rec.id)})[0],
    "PAYMENT_RECEIPT": lambda db, a, rec: payment_doc(db, a, rec.entity_id, {"id": str(rec.id)}),
    "RENEWAL": lambda db, a, rec: renewal_doc(db, a, rec.entity_id, {"id": str(rec.id)}),
    "REDEMPTION_RECEIPT": lambda db, a, rec: release_doc(db, a, rec.entity_id, {"id": str(rec.id)}),
    "NOTICE": lambda db, a, rec: notice_doc(db, a, rec.entity_id, rec.language, {"id": str(rec.id)}),
    "DISPOSAL_RECEIPT": lambda db, a, rec: disposal_doc(db, a, rec.entity_id, {"id": str(rec.id)}),
    "REFUND_RECEIPT": lambda db, a, rec: refund_doc(db, a, rec.entity_id, {"id": str(rec.id)}),
}


def reprint(db: Session, actor: Actor, record_id: uuid.UUID) -> DocumentRecord:
    rec = db.get(DocumentRecord, record_id)
    if rec is None or rec.branch_id not in actor.branch_ids:
        raise not_found("Document")
    fn = REPRINT.get(rec.doc_type)
    if fn is None:
        raise ApiError(422, "VALIDATION_ERROR", "This document type cannot be reprinted")
    return fn(db, actor, rec)


def pdf_bytes(db: Session, rec: DocumentRecord) -> bytes:
    return files_svc.read(db.get(StoredFile, rec.file_id))
