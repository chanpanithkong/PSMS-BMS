# Database dictionary

Current SQLAlchemy model definitions. PostgreSQL migration execution awaits integration testing.

## User

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| username | `Column(String(80), unique=True, nullable=False)` |
| password_hash | `Column(Text, nullable=False)` |
| role | `Column(String(30), nullable=False)` |
| branch_id | `Column(Integer, nullable=False, default=1)` |
| active | `Column(Boolean, default=True, nullable=False)` |

## LoginSession

| Field | Definition |
|---|---|
| token_hash | `Column(String(64), primary_key=True)` |
| user_id | `Column(ForeignKey('users.id'), nullable=False)` |
| expires_at | `Column(DateTime(timezone=True), nullable=False)` |
| last_seen | `Column(DateTime(timezone=True), nullable=False)` |

## Customer

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| name | `Column(String(200), nullable=False)` |
| phone | `Column(String(40), nullable=False)` |
| status | `Column(String(30), default='ACTIVE', nullable=False)` |
| created_at | `Column(DateTime(timezone=True), server_default=func.now())` |

## Item

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| customer_id | `Column(ForeignKey('customers.id'), nullable=False)` |
| name | `Column(String(200), nullable=False)` |
| category | `Column(String(80), nullable=False)` |
| description | `Column(Text, default='')` |
| assessed_value | `Column(money, nullable=False)` |
| status | `Column(String(30), default='DRAFT', nullable=False)` |
| location | `Column(String(100))` |

## Product

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| name | `Column(String(100), nullable=False)` |
| currency | `Column(String(3), nullable=False)` |
| annual_rate | `Column(Numeric(10, 6), nullable=False)` |
| max_ltv | `Column(Numeric(8, 4), nullable=False)` |
| term_days | `Column(Integer, nullable=False)` |
| fee | `Column(money, nullable=False)` |
| status | `Column(String(30), default='DRAFT', nullable=False)` |
| created_by | `Column(ForeignKey('users.id'), nullable=False)` |

## Contract

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| customer_id | `Column(ForeignKey('customers.id'), nullable=False)` |
| item_id | `Column(ForeignKey('items.id'), nullable=False)` |
| product_id | `Column(ForeignKey('loan_products.id'), nullable=False)` |
| principal | `Column(money, nullable=False)` |
| currency | `Column(String(3), nullable=False)` |
| status | `Column(String(30), default='DRAFT', nullable=False)` |
| start_date | `Column(Date)` |
| maturity_date | `Column(Date)` |
| accrued_to | `Column(Date)` |
| annual_rate | `Column(Numeric(10, 6), nullable=False)` |
| fee | `Column(money, nullable=False)` |
| term_days | `Column(Integer, nullable=False)` |
| created_by | `Column(ForeignKey('users.id'), nullable=False)` |

## Charge

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False)` |
| component | `Column(String(20), nullable=False)` |
| amount | `Column(money, nullable=False)` |
| business_date | `Column(Date, nullable=False)` |

## CashSession

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| user_id | `Column(ForeignKey('users.id'), nullable=False)` |
| currency | `Column(String(3), nullable=False)` |
| opening_amount | `Column(money, nullable=False)` |
| counted_amount | `Column(money)` |
| status | `Column(String(20), default='OPEN', nullable=False)` |
| opened_at | `Column(DateTime(timezone=True), server_default=func.now())` |

## Movement

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| session_id | `Column(ForeignKey('cashier_sessions.id'), nullable=False)` |
| contract_id | `Column(ForeignKey('contracts.id'))` |
| amount | `Column(money, nullable=False)` |
| kind | `Column(String(30), nullable=False)` |

## Payment

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False)` |
| amount | `Column(money, nullable=False)` |
| method | `Column(String(20), nullable=False)` |
| reference | `Column(String(100))` |
| business_date | `Column(Date, nullable=False)` |
| user_id | `Column(ForeignKey('users.id'), nullable=False)` |
| key | `Column(String(100), nullable=False)` |

## Allocation

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| payment_id | `Column(ForeignKey('payments.id'), nullable=False)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False)` |
| component | `Column(String(20), nullable=False)` |
| amount | `Column(money, nullable=False)` |

## Audit

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| user_id | `Column(ForeignKey('users.id'), nullable=False)` |
| action | `Column(String(80), nullable=False)` |
| entity | `Column(String(80), nullable=False)` |
| entity_id | `Column(Integer)` |
| detail | `Column(JSON, default=dict)` |
| created_at | `Column(DateTime(timezone=True), server_default=func.now())` |

## Renewal

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False)` |
| payment_id | `Column(ForeignKey('payments.id'), nullable=False, unique=True)` |
| previous_maturity | `Column(Date, nullable=False)` |
| new_maturity | `Column(Date, nullable=False)` |
| created_at | `Column(DateTime(timezone=True), server_default=func.now())` |

## Approval

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| kind | `Column(String(40), nullable=False)` |
| entity_id | `Column(Integer, nullable=False)` |
| requester_id | `Column(ForeignKey('users.id'), nullable=False)` |
| approver_id | `Column(ForeignKey('users.id'))` |
| reason | `Column(Text, nullable=False)` |
| status | `Column(String(20), nullable=False, default='PENDING')` |
| payload | `Column(JSON, nullable=False, default=dict)` |
| created_at | `Column(DateTime(timezone=True), server_default=func.now())` |

## LifecyclePolicy

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| branch_id | `Column(Integer, nullable=False)` |
| product_id | `Column(ForeignKey('loan_products.id'), nullable=False, unique=True)` |
| grace_days | `Column(Integer, nullable=False)` |
| renewal_enabled | `Column(Boolean, nullable=False)` |
| max_renewals | `Column(Integer, nullable=False)` |
| forfeiture_enabled | `Column(Boolean, nullable=False)` |
| minimum_notice_days | `Column(Integer, nullable=False)` |
| created_by | `Column(ForeignKey('users.id'), nullable=False)` |
| status | `Column(String(20), nullable=False, default='DRAFT')` |

## Notice

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False)` |
| channel | `Column(String(30), nullable=False)` |
| reference | `Column(Text, nullable=False)` |
| delivered_on | `Column(Date, nullable=False)` |
| user_id | `Column(ForeignKey('users.id'), nullable=False)` |

## Disposal

| Field | Definition |
|---|---|
| id | `Column(Integer, primary_key=True)` |
| contract_id | `Column(ForeignKey('contracts.id'), nullable=False, unique=True)` |
| approval_id | `Column(ForeignKey('approval_requests.id'), nullable=False)` |
| proceeds | `Column(money, nullable=False)` |
| surplus | `Column(money, nullable=False)` |
| deficit | `Column(money, nullable=False)` |
| reference | `Column(String(100), nullable=False)` |
| created_at | `Column(DateTime(timezone=True), server_default=func.now())` |
