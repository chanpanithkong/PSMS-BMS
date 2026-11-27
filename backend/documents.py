import hashlib
from sqlalchemy import select
from models import Customer, DocumentRecord, Item, PrintTemplate
from document_templates import render_pdf


def issue(session, user, contract, kind, business_day, details, payment=None):
    reference = payment.id if payment else contract.id
    number = f"{kind}-{reference:06d}"
    fields = {"Ticket number": f"PS-{contract.id:06d}", "Branch": str(contract.branch_id),
              "Business date": str(business_day), "Customer": session.get(Customer, contract.customer_id).name,
              "Currency": contract.currency, "Issued by": user.username}
    fields.update({key: str(value) for key, value in details.items() if value is not None})
    template=session.scalar(select(PrintTemplate).where(PrintTemplate.branch_id==contract.branch_id, PrintTemplate.kind==kind, PrintTemplate.status=="ACTIVE"))
    if template:
        fields["Shop"]=template.shop_name
        fields["Owner-supplied terms"]=template.owner_text
    pdf = render_pdf(kind, number, fields)
    session.add(DocumentRecord(branch_id=user.branch_id, contract_id=contract.id, payment_id=payment.id if payment else None,
        number=number, kind=kind, template_version=template.id+1 if template else 1, language="en", issued_by=user.id,
        fields=fields, pdf=pdf, sha256=hashlib.sha256(pdf).hexdigest()))


def issue_terms(session, user, contract):
    item = session.get(Item, contract.item_id)
    details = {"Pledged item": item.name, "Item ID": item.id, "Principal": contract.principal,
               "Maturity date": contract.maturity_date, "Annual interest (%)": contract.annual_rate * 100,
               "Fixed fee": contract.fee, "Interest basis": "Actual days / 365, outstanding principal"}
    for kind in ("CONTRACT", "TICKET"):
        issue(session, user, contract, kind, contract.start_date, details)
