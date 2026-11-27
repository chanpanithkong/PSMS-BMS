import os
import hashlib
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from calculations import interest, rounded, allocate
from maturity import maturity_condition
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Depends, HTTPException, Request, Response, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, func, update
from sqlalchemy.orm import Session as DB

from models import PaymentPosting, Reversal, Refund, DocumentRecord
from documents import issue, issue_terms
from database import Session, db
from models import User, LoginSession, Customer, Item, Product, Contract, Charge, CashSession, Movement, Payment, Allocation, Audit

passwords = PasswordHasher()
ZERO = Decimal("0.00")
CENT = Decimal("0.01")
COMPONENTS = ("FEE", "OVERDUE", "INTEREST", "PRINCIPAL")


def today():
    return datetime.now(ZoneInfo("Asia/Phnom_Penh")).date()


def now():
    return datetime.now(timezone.utc)


def fail(message, status=422):
    raise HTTPException(status, message)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@asynccontextmanager
async def lifespan(app):
    with Session.begin() as session:
        password = os.environ.get("ADMIN_PASSWORD")
        if not session.scalar(select(User).where(User.username == "admin")):
            if not password or len(password) < 12:
                raise RuntimeError("Set ADMIN_PASSWORD to at least 12 characters before first startup")
            session.add(User(username="admin", password_hash=passwords.hash(password), role="OWNER"))
    yield


app = FastAPI(title="PSMS-BMS", version="0.1.0", lifespan=lifespan)
api = "/api/v1"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Input):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    username: str
    password: str


class CustomerInput(Input):
    name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=5, max_length=40)


class ItemInput(Input):
    customer_id: int
    name: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    description: str = ""
    assessed_value: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class ProductInput(Input):
    name: str = Field(min_length=2, max_length=100)
    currency: str = Field(pattern="^(USD|KHR)$")
    annual_rate: Decimal = Field(ge=0, le=10, decimal_places=6)
    max_ltv: Decimal = Field(gt=0, le=1, decimal_places=4)
    term_days: int = Field(gt=0, le=3650)
    fee: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class ContractInput(Input):
    customer_id: int
    item_id: int
    product_id: int
    principal: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class Posting(Input):
    method: str = Field(pattern="^(CASH|BANK|WALLET)$")
    reference: str | None = Field(default=None, max_length=100)
    cashier_session_id: int | None = None


class PayInput(Posting):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class CashInput(Input):
    currency: str = Field(pattern="^(USD|KHR)$")
    opening_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class CloseInput(Input):
    reason: str | None = Field(default=None,max_length=1000)
    counted_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class ReleaseInput(Input):
    recipient_name: str = Field(min_length=2, max_length=200)
    ticket_number: str


class IntakeInput(Input):
    location: str = Field(min_length=1, max_length=100)


class UserInput(Input):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=12, max_length=200)
    role: str = Field(pattern="^(MANAGER|LOAN_OFFICER|CASHIER|CUSTODIAN|ACCOUNTANT|AUDITOR)$")


def current(request: Request, session: DB = Depends(db)):
    token = request.cookies.get("psms_session")
    if not token:
        fail("Sign in required", 401)
    login = session.get(LoginSession, digest(token))
    if not login or login.expires_at <= now() or login.last_seen < now() - timedelta(minutes=15):
        fail("Session expired", 401)
    user = session.get(User, login.user_id)
    if not user or not user.active:
        fail("Account inactive", 401)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("X-PSMS-Request") != "1":
            fail("Request verification failed", 403)
    login.last_seen = now()
    session.commit()
    return user


def require(*roles):
    def check(user: User = Depends(current)):
        if user.role not in ("OWNER", *roles):
            fail("Permission denied", 403)
        return user
    return check


def record(session, user, action, entity, entity_id=None, detail=None):
    session.add(Audit(branch_id=user.branch_id, user_id=user.id, action=action, entity=entity, entity_id=entity_id, detail=detail or {}))


def scoped(session, model, user, ident, lock=False):
    query = select(model).where(model.id == ident, model.branch_id == user.branch_id)
    if lock:
        query = query.with_for_update()
    obj = session.scalar(query)
    if not obj:
        fail("Record not found", 404)
    return obj


def rows(session, model, user, record_id=None):
    query = select(model).where(model.branch_id == user.branch_id)
    if record_id is not None:
        query = query.where(model.id == record_id)
    return session.scalars(query.order_by(model.id.desc()).limit(200)).all()


def save(session, user, model, data, action):
    obj = model(**data, branch_id=user.branch_id)
    session.add(obj)
    session.flush()
    record(session, user, action, model.__tablename__, obj.id)
    session.commit()
    return obj


def totals(session, contract):
    result = {}
    for component in COMPONENTS:
        charges = session.scalar(select(func.coalesce(func.sum(Charge.amount), 0)).where(Charge.contract_id == contract.id, Charge.component == component))
        paid = session.scalar(select(func.coalesce(func.sum(Allocation.amount), 0)).outerjoin(Reversal, Reversal.payment_id == Allocation.payment_id).where(Allocation.contract_id == contract.id, Allocation.component == component, Reversal.payment_id.is_(None)))
        result[component] = charges - paid
    return result


def quote(session, contract):
    values = totals(session, contract)
    if contract.status == "ACTIVE":
        end = max(today(), contract.accrued_to)
        values["INTEREST"] += rounded(interest(values["PRINCIPAL"], contract.annual_rate, contract.accrued_to, end, "M1"), CENT)
    return values


def drawer(session, user, posting, currency, amount, contract_id, kind):
    if posting.method != "CASH":
        if not posting.reference:
            fail("Non-cash reference required")
        return
    cash = scoped(session, CashSession, user, posting.cashier_session_id, True)
    if cash.status != "OPEN" or cash.currency != currency or cash.user_id != user.id:
        fail("An open matching cashier session is required", 409)
    expected = cash.opening_amount + session.scalar(select(func.coalesce(func.sum(Movement.amount), 0)).where(Movement.session_id == cash.id))
    if expected + amount < ZERO:
        fail("Insufficient drawer funds", 409)
    session.add(Movement(session_id=cash.id, contract_id=contract_id, amount=amount, kind=kind))


@app.get(api + "/health/live")
def live():
    return {"status": "ok"}


@app.post(api + "/auth/login")
def login(data: Credentials, response: Response, request: Request, session: DB = Depends(db)):
    if request.headers.get("X-PSMS-Request") != "1":
        fail("Request verification failed", 403)
    user = session.scalar(select(User).where(User.username == data.username.strip(), User.active == True).with_for_update())
    try:
        valid = user and passwords.verify(user.password_hash, data.password)
    except VerificationError:
        valid = False
    if not valid:
        fail("Invalid credentials", 401)
    token = secrets.token_urlsafe(32)
    session.add(LoginSession(token_hash=digest(token), user_id=user.id, expires_at=now() + timedelta(hours=10), last_seen=now()))
    record(session, user, "LOGIN", "users", user.id)
    session.commit()
    response.set_cookie("psms_session", token, httponly=True, secure=os.getenv("SECURE_COOKIE", "true") == "true", samesite="strict", max_age=36000)
    return {"username": user.username, "role": user.role}


@app.get(api + "/auth/me")
def me(user: User = Depends(current)):
    return {"username": user.username, "role": user.role}


@app.post(api + "/auth/logout")
def logout(request: Request, response: Response, session: DB = Depends(db), user: User = Depends(current)):
    login = session.get(LoginSession, digest(request.cookies["psms_session"]))
    if login:
        session.delete(login)
    record(session, user, "LOGOUT", "users", user.id)
    session.commit()
    response.delete_cookie("psms_session")
    return {"ok": True}


@app.get(api + "/customers")
def customers(q: str = "", session: DB = Depends(db), user: User = Depends(current)):
    return session.scalars(select(Customer).where(Customer.branch_id == user.branch_id, Customer.name.ilike("%" + q + "%") | Customer.phone.ilike("%" + q + "%")).order_by(Customer.id.desc()).limit(200)).all()


@app.post(api + "/customers", status_code=201)
def create_customer(data: CustomerInput, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    if session.scalar(select(Customer).where(Customer.branch_id == user.branch_id, Customer.phone == data.phone)):
        fail("Possible duplicate phone number", 409)
    return save(session, user, Customer, data.model_dump(), "CREATE")


@app.get(api + "/items")
def items(record_id: int | None = None, session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, Item, user, record_id)


@app.post(api + "/items", status_code=201)
def create_item(data: ItemInput, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    scoped(session, Customer, user, data.customer_id)
    return save(session, user, Item, data.model_dump(), "CREATE")


@app.get(api + "/loan-products")
def products(record_id: int | None = None, session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, Product, user, record_id)


@app.post(api + "/loan-products", status_code=201)
def create_product(data: ProductInput, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    return save(session, user, Product, {**data.model_dump(), "created_by": user.id}, "CREATE")


@app.post(api + "/loan-products/{ident}/approve")
def approve_product(ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    obj = scoped(session, Product, user, ident, True)
    if obj.created_by == user.id or obj.status != "DRAFT":
        fail("Another authorized user must approve the draft", 409)
    obj.status = "ACTIVE"
    record(session, user, "APPROVE", "loan_products", ident)
    session.commit()
    return obj


@app.get(api + "/contracts")
def contracts(record_id: int | None = None, session: DB = Depends(db), user: User = Depends(current)):
    result = rows(session, Contract, user, record_id)
    output = []
    for contract in result:
        data = {column.name: getattr(contract, column.name) for column in Contract.__table__.columns}
        data["maturity_condition"] = "NOT_APPLICABLE"
        if contract.status == "ACTIVE":
            policy = session.scalar(select(LifecyclePolicy).where(LifecyclePolicy.product_id == contract.product_id, LifecyclePolicy.status == "ACTIVE"))
            data["maturity_condition"] = maturity_condition(today(), contract.maturity_date, policy.grace_days if policy else 0)
        output.append(data)
    return output


@app.post(api + "/contracts", status_code=201)
def create_contract(data: ContractInput, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    customer = scoped(session, Customer, user, data.customer_id)
    item = scoped(session, Item, user, data.item_id, True)
    product = scoped(session, Product, user, data.product_id, True)
    if customer.status != "ACTIVE" or item.customer_id != customer.id or item.status != "DRAFT" or product.status != "ACTIVE":
        fail("Customer, item or product is ineligible", 409)
    if data.principal > item.assessed_value * product.max_ltv:
        fail("Loan exceeds approved loan-to-value limit")
    if session.scalar(select(Contract).where(Contract.item_id == item.id, Contract.status.in_(["DRAFT", "APPROVED", "ACTIVE", "REDEMPTION_PAID"]))):
        fail("Item already has a contract", 409)
    return save(session, user, Contract, {**data.model_dump(), "currency": product.currency, "annual_rate": product.annual_rate, "fee": product.fee, "term_days": product.term_days, "created_by": user.id}, "CREATE")


@app.post(api + "/contracts/{ident}/submit")
def submit(ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    obj = scoped(session, Contract, user, ident, True)
    if obj.status != "DRAFT" or obj.created_by == user.id:
        fail("A different authorized user must approve the draft", 409)
    obj.status = "APPROVED"
    record(session, user, "APPROVE", "contracts", ident)
    session.commit()
    return obj


@app.post(api + "/contracts/{ident}/activate")
def activate(ident: int, data: Posting, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    obj = scoped(session, Contract, user, ident, True)
    if obj.status != "APPROVED":
        fail("Contract must be approved", 409)
    item = scoped(session, Item, user, obj.item_id, True)
    if item.status != "DRAFT":
        fail("Item is unavailable", 409)
    drawer(session, user, data, obj.currency, -obj.principal, obj.id, "DISBURSEMENT")
    obj.start_date = obj.accrued_to = today()
    obj.maturity_date = today() + timedelta(days=obj.term_days)
    obj.status = "ACTIVE"
    item.status = "INTAKE_PENDING"
    for component, amount in [("PRINCIPAL", obj.principal), ("FEE", obj.fee)]:
        if amount:
            session.add(Charge(contract_id=ident, component=component, amount=amount, business_date=today()))
    issue_terms(session, user, obj)
    record(session, user, "ACTIVATE", "contracts", ident)
    session.commit()
    return obj


@app.get(api + "/contracts/{ident}/quote")
def payoff(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    obj = scoped(session, Contract, user, ident)
    values = quote(session, obj)
    return {"balances": {k: str(v) for k, v in values.items()}, "payoff": str(sum(values.values())), "currency": obj.currency}


@app.post(api + "/contracts/{ident}/payments", status_code=201)
def pay(ident: int, data: PayInput, idempotency_key: str = Header(min_length=1, max_length=100), session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    obj = scoped(session, Contract, user, ident, True)
    existing = session.scalar(select(Payment).where(Payment.contract_id == ident, Payment.key == idempotency_key))
    if existing:
        if existing.amount != data.amount or existing.method != data.method or existing.reference != data.reference:
            fail("Idempotency key already used", 409)
        return existing
    if obj.status != "ACTIVE":
        fail("Contract is not active", 409)
    values = quote(session, obj)
    if data.amount > sum(values.values()):
        fail("Payment exceeds payoff")
    accrued = values["INTEREST"] - totals(session, obj)["INTEREST"]
    if accrued:
        session.add(Charge(contract_id=ident, component="INTEREST", amount=accrued, business_date=today()))
    prior_accrual = obj.accrued_to
    obj.accrued_to = today()
    drawer(session, user, data, obj.currency, data.amount, ident, "REPAYMENT")
    payment = Payment(contract_id=ident, amount=data.amount, method=data.method, reference=data.reference, business_date=today(), user_id=user.id, key=idempotency_key)
    session.add(payment)
    session.flush()
    session.add(PaymentPosting(payment_id=payment.id, previous_accrued_to=prior_accrual, interest_charge=accrued, session_id=data.cashier_session_id if data.method == "CASH" else None))
    allocations = allocate(data.amount, values, COMPONENTS)
    for component, amount in allocations.items():
        if amount > ZERO:
            session.add(Allocation(payment_id=payment.id, contract_id=ident, component=component, amount=amount))

    if data.amount == sum(values.values()):
        obj.status = "REDEMPTION_PAID"
    issue(session, user, obj, "RECEIPT", payment.business_date, {
        "Amount received": payment.amount, "Payment method": payment.method, "Reference": payment.reference,
        **{component.title() + " paid": amount for component, amount in allocations.items()},
        "Remaining payoff": sum(values.values()) - data.amount}, payment)
    record(session, user, "PAYMENT", "contracts", ident, {"payment_id": payment.id, "amount": str(data.amount)})
    session.commit()
    return payment


@app.post(api + "/items/{ident}/intake")
def intake(ident: int, data: IntakeInput, session: DB = Depends(db), user: User = Depends(require("CUSTODIAN"))):
    item = scoped(session, Item, user, ident, True)
    if item.status != "INTAKE_PENDING":
        fail("Item is not awaiting intake", 409)
    item.status = "IN_CUSTODY"
    item.location = data.location
    record(session, user, "INTAKE", "items", ident, {"location": data.location})
    session.commit()
    return item


@app.post(api + "/contracts/{ident}/release")
def release(ident: int, data: ReleaseInput, session: DB = Depends(db), user: User = Depends(require("CUSTODIAN"))):
    obj = scoped(session, Contract, user, ident, True)
    item = scoped(session, Item, user, obj.item_id, True)
    if obj.status != "REDEMPTION_PAID" or sum(totals(session, obj).values()) != ZERO or item.status != "IN_CUSTODY":
        fail("Contract is not eligible for release", 409)
    if data.ticket_number != f"PS-{ident:06d}":
        fail("Ticket does not match")
    item.status = "RELEASED"
    obj.status = "REDEEMED"
    issue(session, user, obj, "RELEASE", today(), {
        "Released item": item.name, "Item ID": item.id, "Recipient": data.recipient_name,
        "Remaining payoff": ZERO})
    record(session, user, "RELEASE", "contracts", ident, {"recipient": data.recipient_name})
    session.commit()
    return obj


@app.get(api + "/payments")
def payments(session: DB = Depends(db), user: User = Depends(current)):
    entries = session.execute(select(Payment, Reversal, Refund, PaymentPosting).join(Contract, Contract.id == Payment.contract_id)
        .outerjoin(Reversal, Reversal.payment_id == Payment.id).outerjoin(Refund, Refund.payment_id == Payment.id)
        .outerjoin(PaymentPosting, PaymentPosting.payment_id == Payment.id).where(Contract.branch_id == user.branch_id)
        .order_by(Payment.id.desc()).limit(200)).all()
    return [{"id": p.id, "contract_id": p.contract_id, "amount": str(p.amount), "method": p.method, "business_date": p.business_date,
             "reference": p.reference, "user_id": p.user_id, "status": "REVERSED" if reversal else "POSTED", "can_request_reversal": bool(posting and not reversal),
             "refund_due": str(reversal.refund_due if reversal and not refund else ZERO)} for p, reversal, refund, posting in entries]


@app.get(api + "/cashier-sessions")
def cash_sessions(mine: bool = False, session: DB = Depends(db), user: User = Depends(current)):
    if mine or user.role == "CASHIER":
        return session.scalars(select(CashSession).where(CashSession.branch_id == user.branch_id, CashSession.user_id == user.id).order_by(CashSession.id.desc()).limit(200)).all()
    return rows(session, CashSession, user)


@app.post(api + "/cashier-sessions", status_code=201)
def open_cash(data: CashInput, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    session.scalar(select(User).where(User.id == user.id).with_for_update())
    if session.scalar(select(CashSession).where(CashSession.user_id == user.id, CashSession.currency == data.currency, CashSession.status.in_(["OPEN","RECONCILIATION_PENDING"]))):
        fail("A session is already open", 409)
    return save(session, user, CashSession, {**data.model_dump(), "user_id": user.id}, "OPEN")


@app.post(api + "/cashier-sessions/{ident}/close")
def close_cash(ident: int, data: CloseInput, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    cash = scoped(session, CashSession, user, ident, True)
    if cash.user_id != user.id or cash.status != "OPEN":
        fail("Session cannot be closed", 409)
    expected = cash.opening_amount + session.scalar(select(func.coalesce(func.sum(Movement.amount), 0)).where(Movement.session_id == ident))
    if expected != data.counted_amount:
        if not data.reason or len(data.reason)<5:
            fail(f"Cash difference requires a reason and approval. Expected {expected}", 409)
        cash.counted_amount=data.counted_amount
        cash.status="RECONCILIATION_PENDING"
        return request_approval(session,user,"CASH_DIFFERENCE",ident,data.reason,{"expected":str(expected),"counted":str(data.counted_amount),"currency":cash.currency})
    cash.counted_amount = data.counted_amount
    cash.status = "CLOSED"
    record(session, user, "CLOSE", "cashier_sessions", ident)
    session.commit()
    return cash


@app.get(api + "/users")
def users(session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    return [{"id": u.id, "username": u.username, "role": u.role, "active": u.active} for u in rows(session, User, user)]


@app.post(api + "/users", status_code=201)
def create_user(data: UserInput, session: DB = Depends(db), user: User = Depends(require())):
    username = data.username.strip()
    if len(username) < 3:
        fail("Username requires at least three characters")
    if session.scalar(select(User).where(User.username == username)):
        fail("Username already exists", 409)
    obj = save(session, user, User, {"username": username, "password_hash": passwords.hash(data.password), "role": data.role}, "CREATE")
    return {"id": obj.id, "username": obj.username, "role": obj.role}


@app.get(api + "/audit-logs")
def audits(session: DB = Depends(db), user: User = Depends(require("MANAGER", "AUDITOR"))):
    return rows(session, Audit, user)


@app.get(api + "/dashboard")
def dashboard(session: DB = Depends(db), user: User = Depends(current)):
    all_contracts = session.scalars(select(Contract).where(Contract.branch_id == user.branch_id)).all()
    active = [c for c in all_contracts if c.status == "ACTIVE"]
    grace_by_product = dict(session.execute(select(LifecyclePolicy.product_id, LifecyclePolicy.grace_days).where(LifecyclePolicy.branch_id == user.branch_id, LifecyclePolicy.status == "ACTIVE")).all())
    business_day = today()
    return {
        "customers": session.scalar(select(func.count(Customer.id)).where(Customer.branch_id == user.branch_id)),
        "active_contracts": len(active),
        "overdue": sum(maturity_condition(business_day, c.maturity_date, grace_by_product.get(c.product_id, 0)) == "OVERDUE" for c in active),
        "in_custody": session.scalar(select(func.count(Item.id)).where(Item.branch_id == user.branch_id, Item.status == "IN_CUSTODY")),
        "contracts": all_contracts[-10:][::-1],
    }
from models import Renewal, Approval, LifecyclePolicy, Notice, Disposal


class LifecycleInput(Input):
    product_id: int
    grace_days: int = Field(ge=0, le=365)
    renewal_enabled: bool
    max_renewals: int = Field(ge=0, le=100)
    forfeiture_enabled: bool
    minimum_notice_days: int = Field(ge=1, le=730)


class RenewalPosting(Posting):
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)

class NoticeInput(Input):
    channel: str = Field(min_length=2, max_length=30)
    reference: str = Field(min_length=3, max_length=1000)


class ReasonInput(Input):
    reason: str = Field(min_length=5, max_length=1000)


class DisposalInput(ReasonInput):
    minimum_price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class DisposalPosting(Input):
    proceeds: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    reference: str = Field(min_length=3, max_length=100)


def lifecycle(session, contract):
    policy = session.scalar(select(LifecyclePolicy).where(LifecyclePolicy.product_id == contract.product_id, LifecyclePolicy.status == "ACTIVE"))
    if not policy:
        fail("An approved lifecycle policy is required", 409)
    return policy


@app.get(api + "/lifecycle-policies")
def policies(session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, LifecyclePolicy, user)


@app.post(api + "/lifecycle-policies", status_code=201)
def create_policy(data: LifecycleInput, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    scoped(session, Product, user, data.product_id, True)
    if session.scalar(select(LifecyclePolicy).where(LifecyclePolicy.product_id == data.product_id)):
        fail("Policy already exists; create a new product version", 409)
    return save(session, user, LifecyclePolicy, {**data.model_dump(), "created_by": user.id}, "CREATE")


@app.post(api + "/lifecycle-policies/{ident}/approve")
def approve_policy(ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    policy = scoped(session, LifecyclePolicy, user, ident, True)
    product = scoped(session, Product, user, policy.product_id, True)
    if policy.created_by == user.id or policy.status != "DRAFT":
        fail("A different authorized user must approve the policy", 409)
    if session.scalar(select(Contract).where(Contract.product_id == product.id)):
        fail("Lifecycle rules must be approved before contracts use this product", 409)
    policy.status = "ACTIVE"
    record(session, user, "APPROVE", "lifecycle_policies", ident)
    session.commit()
    return policy


@app.get(api + "/contracts/{ident}/renewal-quote")
def renewal_quote(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    obj = scoped(session, Contract, user, ident)
    policy = lifecycle(session, obj)
    count = session.scalar(select(func.count(Renewal.id)).where(Renewal.contract_id == ident))
    if obj.status != "ACTIVE" or not policy.renewal_enabled or count >= policy.max_renewals or today() > obj.maturity_date + timedelta(days=policy.grace_days):
        fail("Contract is ineligible for renewal", 409)
    balances = quote(session, obj)
    return {"amount": str(sum(balances[k] for k in COMPONENTS if k != "PRINCIPAL")), "new_maturity": max(today(), obj.maturity_date) + timedelta(days=obj.term_days), "currency": obj.currency}


@app.post(api + "/contracts/{ident}/renewals")
def renew(ident: int, data: RenewalPosting, idempotency_key: str = Header(min_length=1, max_length=100), session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    obj = scoped(session, Contract, user, ident, True)
    existing = session.scalar(select(Payment).where(Payment.contract_id == ident, Payment.key == idempotency_key))
    if existing:
        renewal = session.scalar(select(Renewal).where(Renewal.payment_id == existing.id))
        if not renewal or existing.amount != data.amount or existing.method != data.method or existing.reference != data.reference:
            fail("Idempotency key already used", 409)
        return renewal
    terms = renewal_quote(ident, session, user)
    if data.amount != Decimal(terms["amount"]):
        fail("Renewal requires exact settlement of outstanding charges")
    values = quote(session, obj)
    accrued = values["INTEREST"] - totals(session, obj)["INTEREST"]
    if accrued:
        session.add(Charge(contract_id=ident, component="INTEREST", amount=accrued, business_date=today()))
    if data.amount:
        drawer(session, user, data, obj.currency, data.amount, ident, "RENEWAL")
    payment = Payment(contract_id=ident, amount=data.amount, method=data.method, reference=data.reference, business_date=today(), user_id=user.id, key=idempotency_key)
    session.add(payment)
    session.flush()
    for component in COMPONENTS:
        if component != "PRINCIPAL" and values[component] > ZERO:
            session.add(Allocation(payment_id=payment.id, contract_id=ident, component=component, amount=values[component]))
    renewal = Renewal(contract_id=ident, payment_id=payment.id, previous_maturity=obj.maturity_date, new_maturity=terms["new_maturity"])
    session.add(renewal)
    obj.maturity_date = terms["new_maturity"]
    obj.accrued_to = today()
    issue(session, user, obj, "RENEWAL", payment.business_date, {
        "Previous maturity": renewal.previous_maturity, "New maturity": renewal.new_maturity,
        "Amount received": payment.amount, "Method": payment.method, "Reference": payment.reference}, payment)
    record(session, user, "RENEW", "contracts", ident)
    session.commit()
    return renewal


@app.post(api + "/contracts/{ident}/notices")
def notice(ident: int, data: NoticeInput, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    scoped(session, Contract, user, ident, True)
    obj = Notice(contract_id=ident, channel=data.channel, reference=data.reference, delivered_on=today(), user_id=user.id)
    session.add(obj)
    record(session, user, "NOTICE", "contracts", ident)
    session.commit()
    return obj


def forfeiture_check(session, contract):
    policy = lifecycle(session, contract)
    if contract.status != "ACTIVE" or not policy.forfeiture_enabled or today() <= contract.maturity_date + timedelta(days=policy.grace_days):
        fail("Contract is ineligible for forfeiture", 409)
    notice = session.scalar(select(Notice).where(Notice.contract_id == contract.id, Notice.delivered_on >= contract.maturity_date, Notice.delivered_on <= today() - timedelta(days=policy.minimum_notice_days)))
    if not notice:
        fail("Required notice waiting period has not been satisfied", 409)


def request_approval(session, user, kind, ident, reason, payload=None):
    if session.scalar(select(Approval).where(Approval.branch_id == user.branch_id, Approval.kind == kind, Approval.entity_id == ident, Approval.status == "PENDING")):
        fail("An approval is already pending", 409)
    return save(session, user, Approval, {"kind": kind, "entity_id": ident, "requester_id": user.id, "reason": reason, "payload": payload or {}}, "REQUEST")


@app.post(api + "/contracts/{ident}/forfeiture-review")
def request_forfeiture(ident: int, data: ReasonInput, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    obj = scoped(session, Contract, user, ident, True)
    forfeiture_check(session, obj)
    return request_approval(session,user,"FORFEITURE",ident,data.reason)


@app.post(api + "/contracts/{ident}/disposal-request")
def request_disposal(ident: int, data: DisposalInput, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    obj = scoped(session, Contract, user, ident, True)
    if obj.status != "FORFEITED":
        fail("Contract must be forfeited first", 409)
    return request_approval(session,user,"DISPOSAL",ident,data.reason,{"minimum_price": str(data.minimum_price)})


@app.get(api + "/approval-requests")
def approvals(record_id: int | None = None, session: DB = Depends(db), user: User = Depends(require("MANAGER", "AUDITOR", "CASHIER"))):
    if user.role != "CASHIER":
        return rows(session, Approval, user, record_id)
    query = select(Approval).where(Approval.branch_id == user.branch_id, ((Approval.kind == "REFUND") & (Approval.status == "APPROVED")) | ((Approval.kind == "CASH_DIFFERENCE") & (Approval.requester_id == user.id)))
    if record_id is not None:
        query = query.where(Approval.id == record_id)
    return session.scalars(query.order_by(Approval.id.desc()).limit(200)).all()


@app.post(api + "/approval-requests/{ident}/approve")
def approve_request(ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    approval = scoped(session, Approval, user, ident)
    if approval.kind=="CASH_DIFFERENCE":
        cash=scoped(session,CashSession,user,approval.entity_id,True)
        approval=scoped(session,Approval,user,ident,True)
        session.refresh(approval)
        if approval.status!="PENDING" or approval.requester_id==user.id or cash.status!="RECONCILIATION_PENDING":
            fail("A different authorized user must approve the reconciliation",409)
        cash.status="CLOSED"
        approval.status="APPROVED"
        approval.approver_id=user.id
        record(session,user,"CASH_DIFFERENCE_APPROVED","cashier_sessions",cash.id,approval.payload)
        session.commit()
        return approval
    contract = scoped(session, Contract, user, approval.entity_id, True)
    approval = scoped(session, Approval, user, ident, True)
    session.refresh(approval)
    if approval.status != "PENDING" or approval.requester_id == user.id:
        fail("A different authorized user must approve this request", 409)
    if approval.kind == "FORFEITURE":
        forfeiture_check(session, contract)
        item = scoped(session, Item, user, contract.item_id, True)
        if item.status != "IN_CUSTODY":
            fail("Item must be in custody", 409)
        accrued = quote(session, contract)["INTEREST"] - totals(session, contract)["INTEREST"]
        if accrued:
            session.add(Charge(contract_id=contract.id, component="INTEREST", amount=accrued, business_date=today()))
        contract.status = "FORFEITED"
        item.status = "FORFEITED"
    elif approval.kind == "REVERSAL":
        reverse_payment(session, user, approval, contract)
    elif approval.kind == "REFUND":
        payment_id = approval.payload["payment_id"]
        if session.get(Refund, payment_id) or not session.get(Reversal, payment_id):
            fail("No available refund liability", 409)
    elif approval.kind == "DISPOSAL":
        if contract.status != "FORFEITED":
            fail("Contract must be forfeited", 409)
    else:
        fail("Unsupported approval type")
    approval.approver_id = user.id
    approval.status = "APPROVED"
    record(session, user, "APPROVE", "approval_requests", ident)
    session.commit()
    return approval


@app.post(api + "/approval-requests/{ident}/reject")
def reject_request(ident: int, data: ReasonInput, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    approval = scoped(session, Approval, user, ident)
    cash = scoped(session,CashSession,user,approval.entity_id,True) if approval.kind=="CASH_DIFFERENCE" else None
    approval = scoped(session, Approval, user, ident, True)
    session.refresh(approval)
    if approval.status != "PENDING" or approval.requester_id == user.id:
        fail("A different authorized user must decide", 409)
    if cash:
        if cash.status!="RECONCILIATION_PENDING":
            fail("Session is no longer awaiting reconciliation",409)
        cash.status="OPEN"
        cash.counted_amount=None
    approval.status = "REJECTED"
    approval.approver_id = user.id
    record(session,user,"REJECT","approval_requests",ident,{"reason":data.reason})
    session.commit()
    return approval


@app.post(api + "/contracts/{ident}/disposals")
def dispose(ident: int, data: DisposalPosting, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    contract = scoped(session, Contract, user, ident, True)
    approval = session.scalar(select(Approval).where(Approval.branch_id == user.branch_id, Approval.kind == "DISPOSAL", Approval.entity_id == ident, Approval.status == "APPROVED").order_by(Approval.id.desc()).with_for_update().limit(1))
    if contract.status != "FORFEITED" or not approval or data.proceeds < Decimal(approval.payload["minimum_price"]):
        fail("Approved disposal and minimum price required", 409)
    item = scoped(session, Item, user, contract.item_id, True)
    outstanding = sum(totals(session, contract).values())
    disposal = Disposal(contract_id=ident, approval_id=approval.id, proceeds=data.proceeds, surplus=max(ZERO,data.proceeds-outstanding), deficit=max(ZERO,outstanding-data.proceeds), reference=data.reference)
    session.add(disposal)
    item.status = "DISPOSED"
    contract.status = "DISPOSED"
    approval.status = "CONSUMED"
    record(session,user,"DISPOSE","contracts",ident)
    session.commit()
    return disposal


@app.get(api + "/reports/financial")
def financial(session: DB = Depends(db), user: User = Depends(require("MANAGER", "ACCOUNTANT", "AUDITOR"))):
    contracts = session.scalars(select(Contract).where(Contract.branch_id == user.branch_id)).all()
    result = {}
    for contract in contracts:
        currency = result.setdefault(contract.currency, {"disbursed":ZERO,"outstanding_principal":ZERO,"payments":ZERO,"refunds":ZERO})
        if contract.start_date:
            currency["disbursed"] += contract.principal
        if contract.status in ("ACTIVE","REDEMPTION_PAID"):
            currency["outstanding_principal"] += totals(session,contract)["PRINCIPAL"]
        currency["payments"] += session.scalar(select(func.coalesce(func.sum(Payment.amount),0)).outerjoin(Reversal, Reversal.payment_id == Payment.id).where(Payment.contract_id == contract.id, Reversal.payment_id.is_(None)))
        currency["refunds"] += session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).join(Payment, Payment.id == Refund.payment_id).where(Payment.contract_id == contract.id))
    return [{"currency":k, **{field:str(value) for field,value in v.items()}} for k,v in result.items()]

from io import BytesIO
from fastapi.responses import StreamingResponse


@app.get(api + "/reports/financial/export")
def export_financial(format: str = "xlsx", session: DB = Depends(db), user: User = Depends(require("MANAGER", "ACCOUNTANT", "AUDITOR"))):
    data = financial(session, user)
    output = BytesIO()
    headings = ["Currency", "Disbursed", "Outstanding principal", "Net payments", "Refunds paid"]
    values = [[row["currency"], row["disbursed"], row["outstanding_principal"], row["payments"], row["refunds"]] for row in data]
    if format == "xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Financial summary"
        sheet.append(headings)
        for value in values:
            sheet.append([value[0], *[Decimal(v) for v in value[1:]]])
        workbook.save(output)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "pdf":
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        table = Table([headings, *values])
        table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#173b38")), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), 0.5, colors.grey)]))
        SimpleDocTemplate(output).build([Paragraph("PSMS-BMS Financial Summary",getSampleStyleSheet()["Title"]),table])
        mime = "application/pdf"
    else:
        fail("Choose xlsx or pdf")
    record(session,user,"EXPORT","financial")
    session.commit()
    output.seek(0)
    return StreamingResponse(output, media_type=mime, headers={"Content-Disposition": f'attachment; filename="financial-summary.{format}"'})




class TransferInput(IntakeInput):
    reason: str = Field(min_length=3, max_length=500)


@app.post(api + "/items/{ident}/movements")
def transfer_item(ident: int, data: TransferInput, session: DB = Depends(db), user: User = Depends(require("CUSTODIAN"))):
    item = scoped(session, Item, user, ident, True)
    if item.status != "IN_CUSTODY":
        fail("Only items in custody can be transferred", 409)
    if item.location == data.location:
        fail("Choose a different destination", 409)
    previous = item.location
    item.location = data.location
    record(session, user, "TRANSFER", "items", ident, {"from": previous, "to": item.location, "reason": data.reason})
    session.commit()
    return item


@app.get(api + "/items/{ident}/history")
def item_history(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    scoped(session, Item, user, ident)
    contracts = select(Contract.id).where(Contract.item_id == ident, Contract.branch_id == user.branch_id)
    item_events = (Audit.entity == "items") & (Audit.entity_id == ident)
    contract_events = (Audit.entity == "contracts") & Audit.entity_id.in_(contracts) & Audit.action.in_(["ACTIVATE", "RELEASE", "DISPOSE"])
    events = session.scalars(select(Audit).where(Audit.branch_id == user.branch_id, item_events | contract_events).order_by(Audit.id)).all()
    return [{"id": event.id, "action": event.action, "created_at": event.created_at, "user_id": event.user_id,
             "location": (event.detail or {}).get("location") or (event.detail or {}).get("to"),
             "previous_location": (event.detail or {}).get("from")} for event in events]

def correction_payment(session, user, payment_id):
    payment = session.scalar(select(Payment).join(Contract).where(
        Payment.id == payment_id, Contract.branch_id == user.branch_id))
    if not payment:
        fail("Payment not found", 404)
    contract = scoped(session, Contract, user, payment.contract_id, True)
    return payment, contract


def reversible(session, payment, contract):
    posting = session.get(PaymentPosting, payment.id)
    if not posting or contract.status not in ("ACTIVE", "REDEMPTION_PAID"):
        fail("This payment requires manual review", 409)
    if session.get(Reversal, payment.id):
        fail("Payment already reversed", 409)
    later = session.scalar(select(Payment.id).outerjoin(Reversal, Reversal.payment_id == Payment.id).where(
        Payment.contract_id == contract.id, Payment.id > payment.id, Reversal.payment_id.is_(None)).limit(1))
    if later:
        fail("Later payments must be reviewed first", 409)
    return posting


@app.post(api + "/payments/{ident}/reversal-requests")
def request_reversal(ident: int, data: ReasonInput, session: DB = Depends(db), user: User = Depends(require("CASHIER", "MANAGER"))):
    payment, contract = correction_payment(session, user, ident)
    reversible(session, payment, contract)
    return request_approval(session, user, "REVERSAL", contract.id, data.reason, {"payment_id": ident})


def reverse_payment(session, user, approval, contract):
    payment = session.get(Payment, approval.payload["payment_id"])
    posting = reversible(session, payment, contract)
    liability = payment.amount
    if posting.session_id:
        cash = scoped(session, CashSession, user, posting.session_id, True)
        if cash.status == "OPEN":
            balance = cash.opening_amount + session.scalar(select(func.coalesce(func.sum(Movement.amount), 0)).where(Movement.session_id == cash.id))
            if balance < payment.amount:
                fail("Drawer has insufficient funds for reversal", 409)
            session.add(Movement(session_id=cash.id, contract_id=contract.id, amount=-payment.amount, kind="PAYMENT_REVERSAL"))
            liability = ZERO
    if posting.interest_charge:
        session.add(Charge(contract_id=contract.id, component="INTEREST", amount=-posting.interest_charge, business_date=today()))
    contract.status = "ACTIVE"
    contract.accrued_to = posting.previous_accrued_to
    session.add(Reversal(payment_id=payment.id, approval_id=approval.id, business_date=today(), refund_due=liability))
    record(session, user, "REVERSE", "payments", payment.id, {"approval_id": approval.id})


@app.post(api + "/payments/{ident}/refund-requests")
def request_refund(ident: int, data: ReasonInput, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    payment, contract = correction_payment(session, user, ident)
    reversal = session.get(Reversal, payment.id)
    if not reversal or not reversal.refund_due or session.get(Refund, payment.id):
        fail("No available refund liability", 409)
    approved = session.scalars(select(Approval).where(Approval.entity_id == contract.id, Approval.kind == "REFUND", Approval.status == "APPROVED")).all()
    if any(row.payload["payment_id"] == ident for row in approved):
        fail("Refund already approved", 409)
    return request_approval(session,user,"REFUND",contract.id,data.reason,{"payment_id":ident})


@app.post(api + "/approval-requests/{ident}/refund")
def complete_refund(ident: int, data: Posting, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    approval = scoped(session, Approval, user, ident)
    contract = scoped(session, Contract, user, approval.entity_id, True)
    session.refresh(approval, with_for_update=True)
    if approval.kind != "REFUND" or approval.status != "APPROVED":
        fail("Approved refund required", 409)
    payment_id = approval.payload["payment_id"]
    reversal = session.get(Reversal, payment_id)
    if not reversal or not reversal.refund_due or session.get(Refund, payment_id):
        fail("No available refund liability", 409)
    drawer(session, user, data, contract.currency, -reversal.refund_due, contract.id, "REFUND")
    session.add(Refund(payment_id=payment_id, approval_id=ident, user_id=user.id, amount=reversal.refund_due, method=data.method, reference=data.reference, business_date=today()))
    approval.status = "CONSUMED"
    record(session,user,"REFUND","payments",payment_id,{"approval_id":ident})
    session.commit()
    return approval

from models import Attachment
import storage
from fastapi.responses import FileResponse


@app.post(api + "/attachments/{resource}/{ident}", status_code=201)
async def upload_attachment(resource: str, ident: int, request: Request, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    model = {"customers": Customer, "items": Item}.get(resource)
    if model is None:
        fail("Unknown attachment resource", 404)
    scoped(session, model, user, ident)
    media = request.headers.get("content-type", "").lower()
    allowed = {"image/jpeg", "image/png"}
    if resource == "customers":
        allowed.add("application/pdf")
    if media not in allowed:
        fail("Unsupported file format", 415)
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > 10 * 1024 * 1024:
            fail("File exceeds 10 MiB", 413)
        data.extend(part)
    try:
        if media == "application/pdf":
            from pypdf import PdfReader
            if not data.startswith(b"%PDF-") or not len(PdfReader(BytesIO(data), strict=True).pages):
                raise ValueError()
        else:
            from PIL import Image
            with Image.open(BytesIO(data)) as picture:
                if picture.format != {"image/png":"PNG","image/jpeg":"JPEG"}[media] or picture.width * picture.height > 25000000:
                    raise ValueError()
                picture.verify()
    except Exception:
        fail("File content failed validation", 415)
    key = storage.store(data)
    try:
        obj = Attachment(branch_id=user.branch_id, customer_id=ident if resource == "customers" else None,
                         item_id=ident if resource == "items" else None, kind="CUSTOMER_DOCUMENT" if resource == "customers" else "ITEM_PHOTO",
                         storage_key=key, media_type=media, size_bytes=len(data), digest=hashlib.sha256(data).hexdigest(), user_id=user.id)
        session.add(obj)
        session.flush()
        record(session,user,"UPLOAD","attachments",obj.id)
        session.commit()
    except Exception:
        session.rollback()
        (storage.root() / key).unlink(missing_ok=True)
        raise
    return {"id":obj.id, "kind":obj.kind}


@app.get(api + "/attachments/{resource}/{ident}")
def attachments(resource: str, ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER","LOAN_OFFICER"))):
    model = {"customers":Customer,"items":Item}.get(resource)
    if model is None:
        fail("Unknown attachment resource",404)
    scoped(session,model,user,ident)
    field = Attachment.customer_id if resource == "customers" else Attachment.item_id
    results = session.scalars(select(Attachment).where(Attachment.branch_id == user.branch_id, field == ident).order_by(Attachment.id.desc()))
    return [{"id":obj.id,"type":obj.media_type,"bytes":obj.size_bytes,"created_at":obj.created_at} for obj in results]


@app.get(api + "/attachments/{ident}")
def download_attachment(ident:int, session: DB = Depends(db), user: User = Depends(require("MANAGER","LOAN_OFFICER"))):
    obj = scoped(session,Attachment,user,ident)
    path = storage.root() / obj.storage_key
    if not path.is_file():
        fail("Stored file unavailable",404)
    record(session,user,"DOWNLOAD","attachments",ident)
    session.commit()
    extension = {"image/jpeg":"jpg","image/png":"png","application/pdf":"pdf"}[obj.media_type]
    return FileResponse(path,media_type=obj.media_type,filename=f"attachment-{ident}.{extension}",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

@app.get(api + "/documents")
def document_register(contract_id: int | None = None, session: DB = Depends(db), user: User = Depends(current)):
    query = select(DocumentRecord.id, DocumentRecord.number, DocumentRecord.contract_id, DocumentRecord.kind,
                   DocumentRecord.language, DocumentRecord.template_version, DocumentRecord.issued_by,
                   DocumentRecord.created_at, DocumentRecord.sha256).where(DocumentRecord.branch_id == user.branch_id)
    if contract_id is not None:
        query = query.where(DocumentRecord.contract_id == contract_id)
    return [dict(row) for row in session.execute(query.order_by(DocumentRecord.id.desc()).limit(200)).mappings()]


@app.get(api + "/documents/{ident}/pdf")
def document_pdf(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    document = scoped(session, DocumentRecord, user, ident)
    record(session, user, "DOCUMENT_COPY", "document_records", ident)
    session.commit()
    return Response(content=document.pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{document.number}.pdf"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
@app.get(api + "/work-queue")
def work_queue(session: DB = Depends(db), user: User = Depends(current)):
    tasks = []
    def append(task, model, condition, screen):
        ids = session.scalars(select(model.id).where(model.branch_id == user.branch_id, condition)
                              .order_by(model.id).limit(100))
        tasks.extend({"task": task, "record": ident, "screen": screen} for ident in ids)
    if user.role in ("OWNER", "MANAGER"):
        append("Review approval", Approval, (Approval.status == "PENDING") & (Approval.requester_id != user.id), "approval-requests")
        append("Review loan product", Product, (Product.status == "DRAFT") & (Product.created_by != user.id), "loan-products")
        append("Review contract", Contract, (Contract.status == "DRAFT") & (Contract.created_by != user.id), "contracts")
    if user.role in ("OWNER", "CUSTODIAN"):
        append("Confirm intake", Item, Item.status == "INTAKE_PENDING", "items")
        append("Verify release", Contract, Contract.status == "REDEMPTION_PAID", "contracts")
    if user.role in ("OWNER", "CASHIER"):
        append("Disburse loan", Contract, Contract.status == "APPROVED", "contracts")
        append("Pay approved refund", Approval, (Approval.kind == "REFUND") & (Approval.status == "APPROVED"), "approval-requests")
    return tasks

class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


@app.post(api + "/auth/password/change")
def change_password(data: PasswordChange, session: DB = Depends(db), user: User = Depends(current)):
    account = scoped(session, User, user, user.id, True)
    session.refresh(account)
    try:
        passwords.verify(account.password_hash, data.current_password)
    except VerificationError:
        fail("Current password is incorrect", 403)
    if data.current_password == data.new_password:
        fail("Choose a different password")
    account.password_hash = passwords.hash(data.new_password)
    session.execute(delete(LoginSession).where(LoginSession.user_id == account.id))
    record(session, user, "PASSWORD_CHANGED", "users", account.id)
    session.commit()
    response = Response(status_code=204)
    response.delete_cookie("psms_session")
    return response


@app.post(api + "/users/{ident}/deactivate")
def deactivate(ident: int, data: ReasonInput, session: DB = Depends(db), user: User = Depends(require())):
    if ident == user.id:
        fail("You cannot deactivate your own account", 409)
    account = scoped(session, User, user, ident, True)
    if account.role == "OWNER" or not account.active:
        fail("Account cannot be deactivated", 409)
    account.active = False
    session.execute(delete(LoginSession).where(LoginSession.user_id == account.id))
    record(session, user, "DEACTIVATE", "users", ident, {"reason": data.reason})
    session.commit()
    return {"id": ident, "active": False}

@app.get(api + "/customers/{ident}/profile")
def customer_profile(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    customer = scoped(session, Customer, user, ident)
    contracts = session.scalars(select(Contract).where(Contract.customer_id == ident, Contract.branch_id == user.branch_id).order_by(Contract.id.desc())).all()
    items = session.scalars(select(Item).where(Item.customer_id == ident, Item.branch_id == user.branch_id).order_by(Item.id.desc())).all()
    payments = session.execute(select(Payment.id, Payment.contract_id, Payment.amount, Contract.currency, Payment.method, Payment.business_date,
        Reversal.payment_id.label("reversed")).join(Contract, Contract.id == Payment.contract_id).outerjoin(Reversal, Reversal.payment_id == Payment.id)
        .where(Contract.customer_id == ident, Contract.branch_id == user.branch_id).order_by(Payment.id.desc())).mappings()
    identities=[]
    if user.role in ("OWNER","MANAGER","LOAN_OFFICER"):
        masked=session.execute(select(CustomerIdentification.id_type,CustomerIdentification.last_four,CustomerIdentification.issuer,CustomerIdentification.expiry,CustomerIdentification.verified_on)
            .where(CustomerIdentification.customer_id==ident, CustomerIdentification.branch_id==user.branch_id)).mappings()
        identities=[{**dict(r),"last_four":"••••"+r["last_four"]} for r in masked]
    return {"customer": customer, "contracts":contracts, "items":items, "payments":[dict(row) for row in payments],"identifications":identities}


@app.get(api + "/customers/{ident}/eligible-items")
def eligible_items(ident: int, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER","MANAGER"))):
    customer = scoped(session, Customer, user, ident)
    if customer.status != "ACTIVE":
        return []
    reserved = select(Contract.item_id).where(Contract.branch_id == user.branch_id, Contract.status.in_(["DRAFT","APPROVED","ACTIVE","REDEMPTION_PAID"]))
    return session.scalars(select(Item).where(Item.branch_id == user.branch_id, Item.customer_id == ident, Item.status == "DRAFT", Item.id.not_in(reserved)).order_by(Item.name)).all()


@app.get(api + "/cashier-sessions/{ident}/reconciliation")
def reconciliation(ident: int, session: DB = Depends(db), user: User = Depends(require("CASHIER","MANAGER","ACCOUNTANT","AUDITOR"))):
    cash = scoped(session, CashSession, user, ident)
    if user.role == "CASHIER" and cash.user_id != user.id:
        fail("Session not found",404)
    movements = session.scalars(select(Movement).where(Movement.session_id == ident).order_by(Movement.id)).all()
    expected = cash.opening_amount + sum((movement.amount for movement in movements), ZERO)
    return {"session":cash,"expected":str(expected),"difference":str(cash.counted_amount - expected) if cash.counted_amount is not None else None,"movements":movements}


@app.get(api + "/contracts/{ident}/detail")
def contract_detail(ident: int, session: DB = Depends(db), user: User = Depends(current)):
    contract = scoped(session, Contract, user, ident)
    customer = scoped(session, Customer, user, contract.customer_id)
    item = scoped(session, Item, user, contract.item_id)
    product = scoped(session, Product, user, contract.product_id)
    charges = session.scalars(select(Charge).where(Charge.contract_id == ident).order_by(Charge.id)).all()
    allocations = session.execute(select(Allocation.payment_id, Allocation.component, Allocation.amount, Reversal.payment_id.label("reversed"))
        .outerjoin(Reversal, Reversal.payment_id == Allocation.payment_id).where(Allocation.contract_id == ident).order_by(Allocation.id)).mappings()
    return {"contract":contract,"customer":customer.name,"item":item.name,"product":product.name,
        "balances":{key:str(value) for key,value in quote(session,contract).items()},"charges":charges,"allocations":[dict(row) for row in allocations],
        "renewals":session.scalars(select(Renewal).where(Renewal.contract_id==ident).order_by(Renewal.id)).all(),
        "notices":session.scalars(select(Notice).where(Notice.contract_id==ident).order_by(Notice.id)).all(),
        "documents":[dict(row) for row in session.execute(select(DocumentRecord.id,DocumentRecord.number,DocumentRecord.kind,DocumentRecord.created_at).where(DocumentRecord.contract_id==ident,DocumentRecord.branch_id==user.branch_id).order_by(DocumentRecord.id)).mappings()]}

from operational_reports import CATALOG, permitted, run_report


@app.get(api + "/report-catalog")
def report_catalog(user: User = Depends(current)):
    return [{"code":code,"name":spec[0]} for code,spec in CATALOG.items() if permitted(code,user)]


@app.get(api + "/report-catalog/{code}")
def report_rows(code: str, start: date | None = None, end: date | None = None, customer_id: int | None = None,
                window: int = 7, session: DB = Depends(db), user: User = Depends(current)):
    if not permitted(code,user):
        fail("Report unavailable",403)
    day=today()
    start,end=start or day,end or day
    if start>end or not 1<=window<=365:
        fail("Invalid reporting period")
    if code=="03" and customer_id is None:
        fail("Select a customer")
    if customer_id is not None:
        scoped(session,Customer,user,customer_id)
    return {"as_of":day,"report":CATALOG[code][0],"rows":run_report(session,user,code,start,end,customer_id,window,day,quote)}

@app.get(api + "/report-catalog/{code}/excel")
def report_excel(code: str, start: date | None = None, end: date | None = None, customer_id: int | None = None, window:int=7,
                 session: DB = Depends(db), user: User = Depends(current)):
    from openpyxl import Workbook
    report=report_rows(code,start,end,customer_id,window,session,user)
    keys=list(dict.fromkeys(k for row in report["rows"] for k in row))
    book=Workbook()
    sheet=book.active
    sheet.title="RPT-"+code
    sheet.append([report["report"], str(report["as_of"])])
    sheet.append(keys)
    for row in report["rows"]:
        sheet.append([str(row[key]) if key in row and row[key] is not None else None for key in keys])
        for cell in sheet[sheet.max_row]:
            if cell.data_type=="f":
                cell.data_type="s"
    out=BytesIO()
    book.save(out)
    record(session,user,"EXPORT","reports",detail={"report":code})
    session.commit()
    return Response(out.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":f'attachment; filename="RPT-{code}.xlsx"'})

from models import CustomerIdentification, ItemAppraisal, PrintTemplate
from sqlalchemy.exc import IntegrityError
from typing import Literal


class IdentificationInput(Input):
    id_type: str = Field(min_length=2,max_length=50)
    number: str = Field(min_length=5,max_length=120)
    issuer: str = Field(min_length=2,max_length=100)
    expiry: date


@app.post(api + "/customers/{ident}/identifications", status_code=201)
def verify_identity(ident:int,data:IdentificationInput,session:DB=Depends(db),user:User=Depends(require("MANAGER","LOAN_OFFICER"))):
    import hmac
    from cryptography.fernet import Fernet
    key=os.getenv("PSMS_ID_KEY")
    if not key:
        fail("Configure the identity encryption key before recording identification",503)
    scoped(session,Customer,user,ident,True)
    if data.expiry<today():
        fail("Identification has expired")
    number=data.number.upper().strip()
    record_id=CustomerIdentification(branch_id=user.branch_id,customer_id=ident,id_type=data.id_type.upper(),
        number_encrypted=Fernet(key).encrypt(number.encode()),fingerprint=hmac.new(key.encode(),number.encode(),"sha256").hexdigest(),
        last_four=number[-4:],issuer=data.issuer,expiry=data.expiry,verified_by=user.id,verified_on=today())
    session.add(record_id)
    record(session,user,"VERIFY_ID","customers",ident)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail("This identification is already registered",409)
    return {"id":record_id.id}


class AppraisalInput(Input):
    condition: str = Field(min_length=2,max_length=200)
    serial_number: str | None = Field(default=None,max_length=120)
    weight: str | None = Field(default=None,max_length=80)
    purity: str | None = Field(default=None,max_length=80)
    brand: str | None = Field(default=None,max_length=80)
    model: str | None = Field(default=None,max_length=100)


@app.post(api + "/items/{ident}/appraisal")
def appraise(ident:int,data:AppraisalInput,session:DB=Depends(db),user:User=Depends(require("MANAGER","LOAN_OFFICER"))):
    item=scoped(session,Item,user,ident,True)
    if item.status!="DRAFT":
        fail("Only a draft item can be appraised",409)
    obj=session.get(ItemAppraisal,ident)
    if not obj:
        obj=ItemAppraisal(item_id=ident)
        session.add(obj)
    obj.condition=data.condition
    obj.serial_number=data.serial_number
    obj.attributes=data.model_dump(exclude={"condition","serial_number"},exclude_none=True)
    obj.appraiser_id=user.id
    record(session,user,"APPRAISE","items",ident,{"condition":data.condition,"attributes":obj.attributes})
    session.commit()
    return {"id":ident}


class TemplateInput(Input):
    kind: Literal["CONTRACT","TICKET","RECEIPT","RENEWAL","RELEASE"]
    shop_name:str=Field(min_length=2,max_length=160)
    owner_text:str=Field(min_length=1,max_length=4000)


@app.get(api + "/print-templates")
def print_templates(session:DB=Depends(db),user:User=Depends(require("MANAGER"))):
    return rows(session,PrintTemplate,user)


@app.post(api + "/print-templates",status_code=201)
def draft_template(data:TemplateInput,session:DB=Depends(db),user:User=Depends(require("MANAGER"))):
    return save(session,user,PrintTemplate,{**data.model_dump(),"created_by":user.id},"CREATE")


@app.post(api + "/print-templates/{ident}/approve")
def publish_template(ident:int,session:DB=Depends(db),user:User=Depends(require("MANAGER"))):
    obj=scoped(session,PrintTemplate,user,ident,True)
    if obj.created_by==user.id or obj.status!="DRAFT":
        fail("A different authorized user must approve this draft",409)
    session.execute(update(PrintTemplate).where(PrintTemplate.branch_id==user.branch_id,PrintTemplate.kind==obj.kind,PrintTemplate.status=="ACTIVE").values(status="RETIRED"))
    obj.status="ACTIVE"
    obj.approved_by=user.id
    record(session,user,"APPROVE","print_templates",ident)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail("Another version was approved. Refresh and review the current version.",409)
    return obj

from models import InventoryCount, InventoryCountLine


class InventoryInput(Input):
    location: str = Field(min_length=1,max_length=100)


class CountObservation(Input):
    observation: Literal["PRESENT","MISSING","DAMAGED"]
    note: str | None = Field(default=None,max_length=1000)


@app.get(api + "/inventory-counts")
def inventory_counts(session:DB=Depends(db),user:User=Depends(require("CUSTODIAN","MANAGER","AUDITOR"))):
    return rows(session,InventoryCount,user)


@app.post(api + "/inventory-counts",status_code=201)
def start_inventory(data:InventoryInput,session:DB=Depends(db),user:User=Depends(require("CUSTODIAN"))):
    items=session.scalars(select(Item).where(Item.branch_id==user.branch_id,Item.status=="IN_CUSTODY",Item.location==data.location).order_by(Item.id).with_for_update()).all()
    if not items:
        fail("No items in custody at this location",409)
    obj=InventoryCount(branch_id=user.branch_id,location=data.location,created_by=user.id)
    session.add(obj)
    try:
        session.flush()
        session.add_all([InventoryCountLine(count_id=obj.id,item_id=item.id,item_name=item.name) for item in items])
        record(session,user,"COUNT_OPEN","inventory_counts",obj.id)
        session.commit()
    except IntegrityError:
        session.rollback()
        fail("An inventory count is already open for this location",409)
    return obj


@app.get(api + "/inventory-counts/{ident}")
def inventory_detail(ident:int,session:DB=Depends(db),user:User=Depends(require("CUSTODIAN","MANAGER","AUDITOR"))):
    count=scoped(session,InventoryCount,user,ident)
    lines=session.scalars(select(InventoryCountLine).where(InventoryCountLine.count_id==ident).order_by(InventoryCountLine.item_id)).all()
    return {"count":count,"lines":lines}


@app.post(api + "/inventory-counts/{ident}/items/{item_id}")
def observe_inventory(ident:int,item_id:int,data:CountObservation,session:DB=Depends(db),user:User=Depends(require("CUSTODIAN"))):
    count=scoped(session,InventoryCount,user,ident,True)
    line=session.get(InventoryCountLine,(ident,item_id))
    if count.status!="OPEN" or not line:
        fail("Count is closed or item is outside the snapshot",409)
    if data.observation!="PRESENT" and not data.note:
        fail("Explain the discrepancy")
    line.observation=data.observation
    line.note=data.note
    record(session,user,"COUNT_OBSERVATION","inventory_counts",ident,{"item_id":item_id,"observation":data.observation})
    session.commit()
    return line


@app.post(api + "/inventory-counts/{ident}/close")
def finish_inventory(ident:int,session:DB=Depends(db),user:User=Depends(require("MANAGER"))):
    count=scoped(session,InventoryCount,user,ident,True)
    lines=session.scalars(select(InventoryCountLine).where(InventoryCountLine.count_id==ident)).all()
    if count.status!="OPEN" or count.created_by==user.id or any(line.observation is None for line in lines):
        fail("A different reviewer must close a fully observed open count",409)
    count.status="CLOSED"
    count.closed_by=user.id
    record(session,user,"COUNT_CLOSE","inventory_counts",ident,{"discrepancies":sum(line.observation!="PRESENT" for line in lines)})
    session.commit()
    return count

@app.get(api + "/collections")
def collection_queue(session: DB = Depends(db), user: User = Depends(require("MANAGER","LOAN_OFFICER","AUDITOR"))):
    day=today()
    policies={p.product_id:p for p in session.scalars(select(LifecyclePolicy).where(LifecyclePolicy.branch_id==user.branch_id,LifecyclePolicy.status=="ACTIVE"))}
    entries=session.execute(select(Contract,Customer).join(Customer,Customer.id==Contract.customer_id).where(
        Contract.branch_id==user.branch_id,Customer.branch_id==user.branch_id,Contract.status=="ACTIVE",
        Contract.maturity_date<=day+timedelta(days=30)).order_by(Contract.maturity_date,Contract.id)).all()
    result=[]
    for contract,customer in entries:
        policy=policies.get(contract.product_id)
        grace_end=contract.maturity_date+timedelta(days=policy.grace_days if policy else 0)
        last_notice=session.scalar(select(func.max(Notice.delivered_on)).where(Notice.contract_id==contract.id))
        result.append({"id":contract.id,"customer":customer.name,"phone":customer.phone,"currency":contract.currency,
            "maturity_date":contract.maturity_date,"grace_end":grace_end,"status":maturity_condition(day,contract.maturity_date,policy.grace_days if policy else 0),
            "days_overdue":max(0,(day-grace_end).days),"payoff":str(sum(quote(session,contract).values())),
            "last_notice":last_notice})
    return result

class CustomerStatusInput(ReasonInput):
    status: Literal["ACTIVE","RESTRICTED","BLOCKED","INACTIVE","DECEASED"]


@app.post(api + "/customers/{ident}/status")
def change_customer_status(ident:int,data:CustomerStatusInput,session:DB=Depends(db),user:User=Depends(require("MANAGER"))):
    customer=scoped(session,Customer,user,ident,True)
    previous=customer.status
    if previous==data.status:
        fail("Customer already has this status",409)
    customer.status=data.status
    record(session,user,"CUSTOMER_STATUS","customers",ident,{"from":previous,"to":data.status,"reason":data.reason})
    session.commit()
    return customer

class StaffRoleInput(ReasonInput):
    role: Literal["MANAGER","LOAN_OFFICER","CASHIER","CUSTODIAN","ACCOUNTANT","AUDITOR"]


@app.post(api + "/users/{ident}/role")
def change_staff_role(ident:int,data:StaffRoleInput,session:DB=Depends(db),user:User=Depends(require())):
    account=scoped(session,User,user,ident,True)
    if account.id==user.id or account.role=="OWNER" or not account.active:
        fail("This staff role cannot be changed",409)
    if account.role==data.role:
        fail("Staff already has this role",409)
    pending=session.scalar(select(CashSession.id).where(CashSession.user_id==ident,CashSession.status.in_(["OPEN","RECONCILIATION_PENDING"])).limit(1))
    if pending:
        fail("Resolve open cash sessions before changing the role",409)
    previous=account.role
    account.role=data.role
    session.execute(delete(LoginSession).where(LoginSession.user_id==ident))
    record(session,user,"CHANGE_ROLE","users",ident,{"from":previous,"to":data.role,"reason":data.reason})
    session.commit()
    return {"id":account.id,"role":account.role}


@app.post(api + "/users/{ident}/reactivate")
def reactivate_staff(ident:int,data:ReasonInput,session:DB=Depends(db),user:User=Depends(require())):
    account=scoped(session,User,user,ident,True)
    if account.active or account.role=="OWNER":
        fail("Account cannot be reactivated",409)
    account.active=True
    record(session,user,"REACTIVATE","users",ident,{"reason":data.reason})
    session.commit()
    return {"id":ident,"active":True}


@app.get(api + "/dashboard/financial")
def dashboard_financial(session:DB=Depends(db),user:User=Depends(require("MANAGER","ACCOUNTANT","AUDITOR"))):
    day=today()
    start=day-timedelta(days=6)
    contracts=session.scalars(select(Contract).where(Contract.branch_id==user.branch_id)).all()
    currencies=sorted({c.currency for c in contracts})
    result=[]
    for currency in currencies:
        series=[]
        for offset in range(7):
            business_day=start+timedelta(days=offset)
            disbursed=sum((c.principal for c in contracts if c.currency==currency and c.start_date==business_day),ZERO)
            received=session.scalar(select(func.coalesce(func.sum(Payment.amount),0)).join(Contract,Contract.id==Payment.contract_id).where(Contract.branch_id==user.branch_id,Contract.currency==currency,Payment.business_date==business_day))
            reversed_amount=session.scalar(select(func.coalesce(func.sum(Payment.amount),0)).join(Reversal,Reversal.payment_id==Payment.id).join(Contract,Contract.id==Payment.contract_id).where(Contract.branch_id==user.branch_id,Contract.currency==currency,Reversal.business_date==business_day))
            series.append({"date":str(business_day),"disbursed":str(disbursed),"net_payments":str(received-reversed_amount)})
        outstanding=sum((totals(session,c)["PRINCIPAL"] for c in contracts if c.currency==currency and c.status=="ACTIVE"),ZERO)
        result.append({"currency":currency,"outstanding":str(outstanding),"series":series})
    return result

@app.get(api + "/payments/{ident}/detail")
def payment_detail(ident:int,session:DB=Depends(db),user:User=Depends(current)):
    payment=session.scalar(select(Payment).join(Contract,Contract.id==Payment.contract_id).where(Payment.id==ident,Contract.branch_id==user.branch_id))
    if not payment:
        fail("Payment not found",404)
    contract=scoped(session,Contract,user,payment.contract_id)
    reversal=session.get(Reversal,ident)
    refund=session.get(Refund,ident)
    allocations=session.scalars(select(Allocation).where(Allocation.payment_id==ident).order_by(Allocation.id)).all()
    documents=session.execute(select(DocumentRecord.id,DocumentRecord.number,DocumentRecord.kind).where(DocumentRecord.payment_id==ident,DocumentRecord.branch_id==user.branch_id)).mappings()
    return {"payment":{"id":payment.id,"contract_id":contract.id,"currency":contract.currency,"amount":str(payment.amount),"business_date":payment.business_date,"method":payment.method,"reference":payment.reference,"status":"REVERSED" if reversal else "POSTED","refund_due":str(reversal.refund_due if reversal and not refund else ZERO)},"allocations":allocations,"documents":[dict(row) for row in documents]}
