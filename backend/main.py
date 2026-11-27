import os
import hashlib
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Depends, HTTPException, Request, Response, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session as DB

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
    counted_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class ReleaseInput(Input):
    recipient_name: str = Field(min_length=2, max_length=200)
    ticket_number: str


class IntakeInput(Input):
    location: str = Field(min_length=1, max_length=100)


class UserInput(Input):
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


def rows(session, model, user):
    return session.scalars(select(model).where(model.branch_id == user.branch_id).order_by(model.id.desc()).limit(200)).all()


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
        paid = session.scalar(select(func.coalesce(func.sum(Allocation.amount), 0)).where(Allocation.contract_id == contract.id, Allocation.component == component))
        result[component] = charges - paid
    return result


def quote(session, contract):
    values = totals(session, contract)
    if contract.status == "ACTIVE":
        elapsed = max(0, (today() - contract.accrued_to).days)
        values["INTEREST"] += (values["PRINCIPAL"] * contract.annual_rate * elapsed / 365).quantize(CENT, rounding=ROUND_HALF_UP)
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
    user = session.scalar(select(User).where(User.username == data.username, User.active == True))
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
def items(session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, Item, user)


@app.post(api + "/items", status_code=201)
def create_item(data: ItemInput, session: DB = Depends(db), user: User = Depends(require("LOAN_OFFICER", "MANAGER"))):
    scoped(session, Customer, user, data.customer_id)
    return save(session, user, Item, data.model_dump(), "CREATE")


@app.get(api + "/loan-products")
def products(session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, Product, user)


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
def contracts(session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, Contract, user)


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
    obj.accrued_to = today()
    drawer(session, user, data, obj.currency, data.amount, ident, "REPAYMENT")
    payment = Payment(contract_id=ident, amount=data.amount, method=data.method, reference=data.reference, business_date=today(), user_id=user.id, key=idempotency_key)
    session.add(payment)
    session.flush()
    remaining = data.amount
    for component in COMPONENTS:
        amount = min(remaining, values[component])
        if amount > ZERO:
            session.add(Allocation(payment_id=payment.id, contract_id=ident, component=component, amount=amount))
            remaining -= amount
    if data.amount == sum(values.values()):
        obj.status = "REDEMPTION_PAID"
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
    record(session, user, "RELEASE", "contracts", ident, {"recipient": data.recipient_name})
    session.commit()
    return obj


@app.get(api + "/payments")
def payments(session: DB = Depends(db), user: User = Depends(current)):
    return session.scalars(select(Payment).join(Contract).where(Contract.branch_id == user.branch_id).order_by(Payment.id.desc()).limit(200)).all()


@app.get(api + "/cashier-sessions")
def cash_sessions(session: DB = Depends(db), user: User = Depends(current)):
    return rows(session, CashSession, user)


@app.post(api + "/cashier-sessions", status_code=201)
def open_cash(data: CashInput, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    session.scalar(select(User).where(User.id == user.id).with_for_update())
    if session.scalar(select(CashSession).where(CashSession.user_id == user.id, CashSession.currency == data.currency, CashSession.status == "OPEN")):
        fail("A session is already open", 409)
    return save(session, user, CashSession, {**data.model_dump(), "user_id": user.id}, "OPEN")


@app.post(api + "/cashier-sessions/{ident}/close")
def close_cash(ident: int, data: CloseInput, session: DB = Depends(db), user: User = Depends(require("CASHIER"))):
    cash = scoped(session, CashSession, user, ident, True)
    if cash.user_id != user.id or cash.status != "OPEN":
        fail("Session cannot be closed", 409)
    expected = cash.opening_amount + session.scalar(select(func.coalesce(func.sum(Movement.amount), 0)).where(Movement.session_id == ident))
    if expected != data.counted_amount:
        fail(f"Cash difference requires reconciliation. Expected {expected}", 409)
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
    if session.scalar(select(User).where(User.username == data.username)):
        fail("Username already exists", 409)
    obj = save(session, user, User, {"username": data.username, "password_hash": passwords.hash(data.password), "role": data.role}, "CREATE")
    return {"id": obj.id, "username": obj.username, "role": obj.role}


@app.get(api + "/audit-logs")
def audits(session: DB = Depends(db), user: User = Depends(require("MANAGER", "AUDITOR"))):
    return rows(session, Audit, user)


@app.get(api + "/dashboard")
def dashboard(session: DB = Depends(db), user: User = Depends(current)):
    all_contracts = session.scalars(select(Contract).where(Contract.branch_id == user.branch_id)).all()
    active = [c for c in all_contracts if c.status == "ACTIVE"]
    return {
        "customers": session.scalar(select(func.count(Customer.id)).where(Customer.branch_id == user.branch_id)),
        "active_contracts": len(active),
        "overdue": sum(c.maturity_date < today() for c in active),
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
def approvals(session: DB = Depends(db), user: User = Depends(require("MANAGER", "AUDITOR"))):
    return rows(session, Approval, user)


@app.post(api + "/approval-requests/{ident}/approve")
def approve_request(ident: int, session: DB = Depends(db), user: User = Depends(require("MANAGER"))):
    approval = scoped(session, Approval, user, ident, True)
    if approval.status != "PENDING" or approval.requester_id == user.id:
        fail("A different authorized user must approve this request", 409)
    contract = scoped(session, Contract, user, approval.entity_id, True)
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
    approval = scoped(session, Approval, user, ident, True)
    if approval.status != "PENDING" or approval.requester_id == user.id:
        fail("A different authorized user must decide", 409)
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
        currency = result.setdefault(contract.currency, {"disbursed":ZERO,"outstanding_principal":ZERO,"payments":ZERO})
        if contract.start_date:
            currency["disbursed"] += contract.principal
        if contract.status in ("ACTIVE","REDEMPTION_PAID"):
            currency["outstanding_principal"] += totals(session,contract)["PRINCIPAL"]
        currency["payments"] += session.scalar(select(func.coalesce(func.sum(Payment.amount),0)).where(Payment.contract_id == contract.id))
    return [{"currency":k, **{field:str(value) for field,value in v.items()}} for k,v in result.items()]

