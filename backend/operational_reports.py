"""Read-only operational reports over the current branch ledger."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from models import (Contract, Item, Customer, Payment, Allocation, Charge, Approval,
                    Reversal, Refund, Audit, CashSession, Movement, Disposal, LifecyclePolicy, Notice)

FINANCE = {"MANAGER", "ACCOUNTANT", "AUDITOR"}
CATALOG = {
    "01": ("Active contracts", FINANCE | {"LOAN_OFFICER"}),
    "02": ("Outstanding principal", FINANCE),
    "03": ("Customer transaction history", FINANCE | {"LOAN_OFFICER"}),
    "04": ("Daily disbursements", FINANCE),
    "05": ("Daily repayments", FINANCE),
    "06": ("Interest and fee income", {"ACCOUNTANT","AUDITOR"}),
    "07": ("Upcoming maturities", {"MANAGER","LOAN_OFFICER"}),
    "08": ("Overdue contracts", {"MANAGER","LOAN_OFFICER","AUDITOR"}),
    "09": ("Items in custody", {"MANAGER","CUSTODIAN","AUDITOR"}),
    "10": ("Item releases", {"MANAGER","CUSTODIAN","AUDITOR"}),
    "11": ("Item disposals", FINANCE),
    "12": ("Cashier reconciliation", FINANCE | {"CASHIER"}),
    "13": ("User activity", {"AUDITOR"}),
    "14": ("Refunds and reversals", FINANCE),
    "15": ("Daily financial summary", {"ACCOUNTANT"}),
    "16": ("Audit exceptions", {"AUDITOR"}),
}


def permitted(code,user):
    return code in CATALOG and (user.role == "OWNER" or user.role in CATALOG[code][1])


def run_report(session,user,code,start,end,customer_id,window,day,quote):
    branch=user.branch_id
    def scoped_rows(model):
        return session.scalars(select(model).where(model.branch_id == branch).order_by(model.id)).all()
    contracts=scoped_rows(Contract)
    by_id={c.id:c for c in contracts}
    customers={c.id:c.name for c in scoped_rows(Customer)}
    def selected(c):
        return customer_id is None or c.customer_id == customer_id
    def within(value):
        return value is not None and start <= value <= end
    def base(c):
        return {"contract":c.id,"customer":customers.get(c.customer_id),"currency":c.currency}
    rows=[]
    if code in ("01","02","07","08"):
        grace={p.product_id:p.grace_days for p in scoped_rows(LifecyclePolicy) if p.status=="ACTIVE"}
        for c in contracts:
            if c.status != "ACTIVE" or not selected(c):
                continue
            days=(day-c.maturity_date).days
            grace_end=c.maturity_date+timedelta(days=grace.get(c.product_id,0))
            if code=="07" and not day <= c.maturity_date <= day+timedelta(days=window):
                continue
            if code=="08" and day <= grace_end:
                continue
            amounts=quote(session,c)
            rows.append({**base(c),"maturity":c.maturity_date,"principal_due":amounts["PRINCIPAL"],
                         "interest_due":amounts["INTEREST"],"payoff_today":sum(amounts.values()),"days_past_maturity":max(0,days),"grace_end":grace_end})
    elif code=="09":
        for item in scoped_rows(Item):
            if item.status=="IN_CUSTODY" and (customer_id is None or item.customer_id==customer_id):
                rows.append({"item":item.name,"category":item.category,"location":item.location,"customer":customers[item.customer_id],"assessed_value":item.assessed_value})
    elif code=="12":
        for cash in scoped_rows(CashSession):
            if (user.role=="CASHIER" and cash.user_id!=user.id) or not within(cash.opened_at.astimezone(day_zone()).date()):
                continue
            amounts=session.scalars(select(Movement.amount).where(Movement.session_id==cash.id)).all()
            expected=cash.opening_amount+sum(amounts)
            rows.append({"session":cash.id,"cashier":cash.user_id,"currency":cash.currency,"opening":cash.opening_amount,"cash_in":sum(v for v in amounts if v>0),"cash_out":-sum(v for v in amounts if v<0),"expected":expected,"counted":cash.counted_amount,"difference":cash.counted_amount-expected if cash.counted_amount is not None else None,"status":cash.status})
    elif code in ("10","13","16"):
        for event in scoped_rows(Audit):
            if not within(event.created_at.astimezone(day_zone()).date()):
                continue
            if code=="10" and event.action!="RELEASE":
                continue
            if code=="16" and event.action not in ("REVERSE","REFUND","REJECT","DEACTIVATE","FORFEITURE","DISPOSE"):
                continue
            rows.append({"time":event.created_at,"action":event.action,"staff":event.user_id,"entity":event.entity,"record":event.entity_id})
    elif code=="11":
        for d in session.scalars(select(Disposal).join(Contract).where(Contract.branch_id==branch)):
            if within(d.created_at.astimezone(day_zone()).date()) and selected(by_id[d.contract_id]):
                rows.append({**base(by_id[d.contract_id]),"proceeds":d.proceeds,"surplus":d.surplus,"deficit":d.deficit,"reference":d.reference})
    else:
        events=[]
        for c in contracts:
            if selected(c) and within(c.start_date):
                events.append({**base(c),"date":c.start_date,"event":"Disbursement","amount":c.principal})
        payments=session.scalars(select(Payment).join(Contract).where(Contract.branch_id==branch)).all()
        for p in payments:
            c=by_id[p.contract_id]
            if not selected(c):
                continue
            reverse=session.get(Reversal,p.id)
            refund=session.get(Refund,p.id)
            allocations=session.scalars(select(Allocation).where(Allocation.payment_id==p.id)).all()
            for kind, when, sign in [("Payment",p.business_date,1),("Reversal",reverse.business_date if reverse else None,-1)]:
                if within(when):
                    components={part.component.lower():part.amount*sign for part in allocations}
                    events.append({**base(c),"date":when,"event":kind,"receipt":p.id,"method":p.method,"amount":sign*p.amount,**components})
            if refund and within(refund.business_date):
                events.append({**base(c),"date":refund.business_date,"event":"Refund","receipt":p.id,"method":refund.method,"amount":refund.amount})
        if code=="15":
            days={}
            for e in events:
                group=days.setdefault((e["date"],e["currency"]),{"date":e["date"],"currency":e["currency"],"disbursements":0,"net_payments":0,"refunds":0})
                group[{"Disbursement":"disbursements","Payment":"net_payments","Reversal":"net_payments","Refund":"refunds"}[e["event"]]]+=e["amount"]
            rows=list(days.values())
        else:
            kinds={"03":{"Payment","Disbursement","Reversal","Refund"},"04":{"Disbursement"},"05":{"Payment","Reversal"},"06":{"Payment","Reversal"},"14":{"Refund","Reversal"}}[code]
            for e in sorted(events,key=lambda event:event["date"]):
                if e["event"] in kinds:
                    if code=="06":
                        rows.append({k:e.get(k,0) for k in ("date","contract","currency","receipt","event","interest","fee","overdue")})
                    else:
                        rows.append(e)
    return [{k:str(v) if isinstance(v,Decimal) else v for k,v in r.items()} for r in rows]


def day_zone():
    from zoneinfo import ZoneInfo
    return ZoneInfo("Asia/Phnom_Penh")
