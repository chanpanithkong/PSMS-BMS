from sqlalchemy import LargeBinary, Column, Integer, String, Date, DateTime, Numeric, ForeignKey, Boolean, Text, JSON, UniqueConstraint, CheckConstraint, func
from database import Base

money = Numeric(18, 2)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False)
    password_hash = Column(Text, nullable=False)
    role = Column(String(30), nullable=False)
    branch_id = Column(Integer, nullable=False, default=1)
    active = Column(Boolean, default=True, nullable=False)


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_seen = Column(DateTime(timezone=True), nullable=False)


class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    name = Column(String(200), nullable=False)
    phone = Column(String(40), nullable=False)
    status = Column(String(30), default="ACTIVE", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Item(Base):
    __tablename__ = "items"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    customer_id = Column(ForeignKey("customers.id"), nullable=False)
    name = Column(String(200), nullable=False)
    category = Column(String(80), nullable=False)
    description = Column(Text, default="")
    assessed_value = Column(money, nullable=False)
    status = Column(String(30), default="DRAFT", nullable=False)
    location = Column(String(100))
    __table_args__ = (CheckConstraint("assessed_value > 0"),)


class Product(Base):
    __tablename__ = "loan_products"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    name = Column(String(100), nullable=False)
    currency = Column(String(3), nullable=False)
    annual_rate = Column(Numeric(10, 6), nullable=False)
    max_ltv = Column(Numeric(8, 4), nullable=False)
    term_days = Column(Integer, nullable=False)
    fee = Column(money, nullable=False)
    status = Column(String(30), default="DRAFT", nullable=False)
    created_by = Column(ForeignKey("users.id"), nullable=False)


class Contract(Base):
    __tablename__ = "contracts"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    customer_id = Column(ForeignKey("customers.id"), nullable=False)
    item_id = Column(ForeignKey("items.id"), nullable=False)
    product_id = Column(ForeignKey("loan_products.id"), nullable=False)
    principal = Column(money, nullable=False)
    currency = Column(String(3), nullable=False)
    status = Column(String(30), default="DRAFT", nullable=False)
    start_date = Column(Date)
    maturity_date = Column(Date)
    accrued_to = Column(Date)
    annual_rate = Column(Numeric(10, 6), nullable=False)
    fee = Column(money, nullable=False)
    term_days = Column(Integer, nullable=False)
    created_by = Column(ForeignKey("users.id"), nullable=False)
    __table_args__ = (CheckConstraint("principal > 0"),)


class Charge(Base):
    __tablename__ = "loan_charges"
    id = Column(Integer, primary_key=True)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    component = Column(String(20), nullable=False)
    amount = Column(money, nullable=False)
    business_date = Column(Date, nullable=False)


class CashSession(Base):
    __tablename__ = "cashier_sessions"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    currency = Column(String(3), nullable=False)
    opening_amount = Column(money, nullable=False)
    counted_amount = Column(money)
    status = Column(String(20), default="OPEN", nullable=False)
    opened_at = Column(DateTime(timezone=True), server_default=func.now())


class Movement(Base):
    __tablename__ = "cash_movements"
    id = Column(Integer, primary_key=True)
    session_id = Column(ForeignKey("cashier_sessions.id"), nullable=False)
    contract_id = Column(ForeignKey("contracts.id"))
    amount = Column(money, nullable=False)
    kind = Column(String(30), nullable=False)


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    amount = Column(money, nullable=False)
    method = Column(String(20), nullable=False)
    reference = Column(String(100))
    business_date = Column(Date, nullable=False)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    key = Column(String(100), nullable=False)
    __table_args__ = (UniqueConstraint("contract_id", "key"),)


class Allocation(Base):
    __tablename__ = "payment_allocations"
    id = Column(Integer, primary_key=True)
    payment_id = Column(ForeignKey("payments.id"), nullable=False)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    component = Column(String(20), nullable=False)
    amount = Column(money, nullable=False)


class Audit(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    action = Column(String(80), nullable=False)
    entity = Column(String(80), nullable=False)
    entity_id = Column(Integer)
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
class Renewal(Base):
    __tablename__ = "contract_renewals"
    id = Column(Integer, primary_key=True)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    payment_id = Column(ForeignKey("payments.id"), nullable=False, unique=True)
    previous_maturity = Column(Date, nullable=False)
    new_maturity = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    __tablename__ = "approval_requests"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    kind = Column(String(40), nullable=False)
    entity_id = Column(Integer, nullable=False)
    requester_id = Column(ForeignKey("users.id"), nullable=False)
    approver_id = Column(ForeignKey("users.id"))
    reason = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="PENDING")
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class LifecyclePolicy(Base):
    __tablename__ = "lifecycle_policies"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    product_id = Column(ForeignKey("loan_products.id"), nullable=False, unique=True)
    grace_days = Column(Integer, nullable=False)
    renewal_enabled = Column(Boolean, nullable=False)
    max_renewals = Column(Integer, nullable=False)
    forfeiture_enabled = Column(Boolean, nullable=False)
    minimum_notice_days = Column(Integer, nullable=False)
    created_by = Column(ForeignKey("users.id"), nullable=False)
    status = Column(String(20), nullable=False, default="DRAFT")


class Notice(Base):
    __tablename__ = "customer_notices"
    id = Column(Integer, primary_key=True)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    channel = Column(String(30), nullable=False)
    reference = Column(Text, nullable=False)
    delivered_on = Column(Date, nullable=False)
    user_id = Column(ForeignKey("users.id"), nullable=False)


class Disposal(Base):
    __tablename__ = "item_disposals"
    id = Column(Integer, primary_key=True)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False, unique=True)
    approval_id = Column(ForeignKey("approval_requests.id"), nullable=False)
    proceeds = Column(money, nullable=False)
    surplus = Column(money, nullable=False)
    deficit = Column(money, nullable=False)
    reference = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class PaymentPosting(Base):
    __tablename__ = "payment_postings"
    payment_id = Column(ForeignKey("payments.id"), primary_key=True)
    session_id = Column(ForeignKey("cashier_sessions.id"))
    previous_accrued_to = Column(Date, nullable=False)
    interest_charge = Column(money, nullable=False)


class Reversal(Base):
    __tablename__ = "payment_reversals"
    payment_id = Column(ForeignKey("payments.id"), primary_key=True)
    approval_id = Column(ForeignKey("approval_requests.id"), nullable=False, unique=True)
    business_date = Column(Date, nullable=False)
    refund_due = Column(money, nullable=False)


class Refund(Base):
    __tablename__ = "refunds"
    payment_id = Column(ForeignKey("payment_reversals.payment_id"), primary_key=True)
    approval_id = Column(ForeignKey("approval_requests.id"), nullable=False, unique=True)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    amount = Column(money, nullable=False)
    method = Column(String(20), nullable=False)
    reference = Column(String(100))
    business_date = Column(Date, nullable=False)

class MaturityEvaluation(Base):
    __tablename__ = "maturity_evaluations"
    contract_id = Column(ForeignKey("contracts.id"), primary_key=True)
    business_date = Column(Date, primary_key=True)
    maturity_date = Column(Date, nullable=False)
    condition = Column(String(24), nullable=False)

class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    customer_id = Column(ForeignKey("customers.id"))
    item_id = Column(ForeignKey("items.id"))
    kind = Column(String(24), nullable=False)
    storage_key = Column(String(64), unique=True, nullable=False)
    media_type = Column(String(50), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    digest = Column(String(64), nullable=False)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (CheckConstraint("(customer_id IS NULL) <> (item_id IS NULL)"),)

class DocumentRecord(Base):
    __tablename__ = "document_records"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    contract_id = Column(ForeignKey("contracts.id"), nullable=False)
    payment_id = Column(ForeignKey("payments.id"))
    number = Column(String(64), nullable=False, unique=True)
    kind = Column(String(30), nullable=False)
    template_version = Column(Integer, nullable=False)
    language = Column(String(8), nullable=False)
    issued_by = Column(ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    fields = Column(JSON, nullable=False)
    pdf = Column(LargeBinary, nullable=False)
    sha256 = Column(String(64), nullable=False)


class CustomerIdentification(Base):
    __tablename__ = "customer_identifications"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    customer_id = Column(ForeignKey("customers.id"), nullable=False)
    id_type = Column(String(50), nullable=False)
    number_encrypted = Column(LargeBinary, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    last_four = Column(String(4), nullable=False)
    issuer = Column(String(100), nullable=False)
    expiry = Column(Date, nullable=False)
    verified_by = Column(ForeignKey("users.id"), nullable=False)
    verified_on = Column(Date, nullable=False)
    __table_args__ = (UniqueConstraint("branch_id","id_type","fingerprint"),)


class ItemAppraisal(Base):
    __tablename__ = "item_appraisals"
    item_id = Column(ForeignKey("items.id"), primary_key=True)
    condition = Column(String(200), nullable=False)
    serial_number = Column(String(120))
    attributes = Column(JSON, nullable=False)
    appraiser_id = Column(ForeignKey("users.id"), nullable=False)


class PrintTemplate(Base):
    __tablename__ = "print_templates"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    kind = Column(String(30), nullable=False)
    shop_name = Column(String(160), nullable=False)
    owner_text = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="DRAFT")
    created_by = Column(ForeignKey("users.id"), nullable=False)
    approved_by = Column(ForeignKey("users.id"))

class InventoryCount(Base):
    __tablename__ = "inventory_counts"
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, nullable=False)
    location = Column(String(100), nullable=False)
    status = Column(String(24), nullable=False, default="OPEN")
    created_by = Column(ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    closed_by = Column(ForeignKey("users.id"))


class InventoryCountLine(Base):
    __tablename__ = "inventory_count_lines"
    count_id = Column(ForeignKey("inventory_counts.id"), primary_key=True)
    item_id = Column(ForeignKey("items.id"), primary_key=True)
    item_name = Column(String(200), nullable=False)
    observation = Column(String(24))
    note = Column(Text)
