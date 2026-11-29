"""NFR-PERF-006 / TST-306: the daily maturity/overdue evaluation (including the ledger integrity check) completes within
10 minutes for 20,000 active contracts. Opt-in because it builds 20,000 contracts:

    PSMS_SCALE=20000 python -m pytest tests/test_batch_scale.py -s

One contract is created through the real API (approval, disbursement, intake and a partial payment) and its database
rows — contract, terms version, ledger charges, payments and allocations — are copied with fresh ids and numbers, so
every copy is a complete, ledger-consistent contract.
"""
import os
import time
from datetime import date

import pytest
from sqlalchemy import func, select, text

from app.core.db import SessionLocal
from app.models.contracts import PawnContract
from app.services import collections
from app.worker import system_actor
from tests.shop import active_contract, on, setup_shop

N = int(os.environ.get("PSMS_SCALE", "0"))
pytestmark = pytest.mark.skipif(N < 2, reason="set PSMS_SCALE=20000 to run the batch-scale test")

CLONE = """
CREATE TEMP TABLE m AS SELECT g, gen_random_uuid() AS cid, gen_random_uuid() AS tid FROM generate_series(1, :n) g;
INSERT INTO pawn_contracts (id, branch_id, draft_number, contract_number, ticket_number, customer_id, loan_product_id, status,
  currency, requested_principal, requested_start_date, current_terms_id, maturity_date, grace_end_date, interest_paid_to,
  overdue_charged_to, renewal_count, ltv, approval_request_id, approval_reasons, created_by, submitted_at, approved_by,
  approved_at, activated_by, activated_at, disbursement_method, disbursement_reference, net_disbursed,
  disbursement_session_id, redemption_payment_id, closed_at, cancel_reason, arrangement_until, row_version, created_at)
SELECT m.cid, c.branch_id, c.draft_number || '-' || m.g, c.contract_number || '-' || m.g, c.ticket_number || '-' || m.g,
  c.customer_id, c.loan_product_id, c.status, c.currency, c.requested_principal, c.requested_start_date, NULL,
  c.maturity_date, c.grace_end_date, c.interest_paid_to, c.overdue_charged_to, c.renewal_count, c.ltv, NULL,
  c.approval_reasons, c.created_by, c.submitted_at, c.approved_by, c.approved_at, c.activated_by, c.activated_at,
  c.disbursement_method, c.disbursement_reference, c.net_disbursed, c.disbursement_session_id, NULL, c.closed_at,
  c.cancel_reason, c.arrangement_until, c.row_version, c.created_at
FROM pawn_contracts c, m WHERE c.id = :cid;
INSERT INTO contract_terms (id, contract_id, version_no, reason, effective_from, principal_at_start, start_date,
  accrual_start_date, maturity_date, grace_end_date, interest_method, rate, rate_unit, params, product_id, product_code,
  product_version, created_by, created_at)
SELECT m.tid, m.cid, t.version_no, t.reason, t.effective_from, t.principal_at_start, t.start_date, t.accrual_start_date,
  t.maturity_date, t.grace_end_date, t.interest_method, t.rate, t.rate_unit, t.params, t.product_id, t.product_code,
  t.product_version, t.created_by, t.created_at
FROM contract_terms t, m WHERE t.contract_id = :cid;
UPDATE pawn_contracts p SET current_terms_id = m.tid FROM m WHERE p.id = m.cid;
INSERT INTO loan_charges (id, contract_id, component, amount, currency, period_from, period_to, business_date, fee_code,
  terms_id, calc_detail, source_type, source_id, reverses_charge_id, status, created_by, created_at)
SELECT gen_random_uuid(), m.cid, l.component, l.amount, l.currency, l.period_from, l.period_to, l.business_date, l.fee_code,
  m.tid, l.calc_detail, l.source_type, l.source_id, NULL, l.status, l.created_by, l.created_at
FROM loan_charges l, m WHERE l.contract_id = :cid;
CREATE TEMP TABLE pm AS SELECT m.g, m.cid, m.tid, p.id AS old_id, gen_random_uuid() AS new_id
FROM payments p, m WHERE p.contract_id = :cid;
INSERT INTO payments (id, branch_id, receipt_number, contract_id, payment_type, amount, cash_rounding, currency, method,
  external_reference, business_date, received_at, cashier_session_id, idempotency_key, terms_id, interest_paid_to_before,
  interest_paid_to_after, overdue_charged_to_before, overdue_charged_to_after, status_before, balances_after,
  duplicate_confirmation_reason, status, recorded_by, notes, created_at)
SELECT pm.new_id, p.branch_id, p.receipt_number || '-' || pm.g, pm.cid, p.payment_type, p.amount, p.cash_rounding,
  p.currency, p.method, p.external_reference, p.business_date, p.received_at, p.cashier_session_id, NULL, pm.tid,
  p.interest_paid_to_before, p.interest_paid_to_after, p.overdue_charged_to_before, p.overdue_charged_to_after,
  p.status_before, p.balances_after, p.duplicate_confirmation_reason, p.status, p.recorded_by, p.notes, p.created_at
FROM payments p JOIN pm ON pm.old_id = p.id;
INSERT INTO payment_allocations (id, payment_id, contract_id, component, amount, period_from, period_to, status,
  cancelled_by_reversal_id)
SELECT gen_random_uuid(), pm.new_id, pm.cid, a.component, a.amount, a.period_from, a.period_to, a.status, NULL
FROM payment_allocations a JOIN pm ON pm.old_id = a.payment_id;
CREATE TEMP TABLE im AS SELECT m.g, m.cid, ci.item_id AS old_id, gen_random_uuid() AS new_id
FROM contract_items ci, m WHERE ci.contract_id = :cid;
INSERT INTO pawn_items (id, branch_id, item_number, customer_id, category_id, description, brand, model, serial_number,
  serial_duplicate_reason, quantity, attributes, identifying_marks, condition_grade, condition_notes, checklist, accessories,
  currency, market_value, assessed_value, valuation_basis, valuation_date, valuation_approval_id, appraised_by, appraised_at,
  status, current_location_id, seal_number, intake_confirmed_at, created_by, row_version, created_at)
SELECT im.new_id, i.branch_id, i.item_number || '-' || im.g, i.customer_id, i.category_id, i.description, i.brand, i.model,
  NULL, i.serial_duplicate_reason, i.quantity, i.attributes, i.identifying_marks, i.condition_grade, i.condition_notes,
  i.checklist, i.accessories, i.currency, i.market_value, i.assessed_value, i.valuation_basis, i.valuation_date, NULL,
  i.appraised_by, i.appraised_at, i.status, i.current_location_id, i.seal_number, i.intake_confirmed_at, i.created_by,
  i.row_version, i.created_at
FROM pawn_items i JOIN im ON im.old_id = i.id;
INSERT INTO contract_items (contract_id, item_id, assessed_value_at_pledge, active)
SELECT im.cid, im.new_id, ci.assessed_value_at_pledge, ci.active FROM contract_items ci JOIN im ON im.old_id = ci.item_id
WHERE ci.contract_id = :cid;
"""


def test_daily_evaluation_of_20000_contracts_within_10_minutes(users):
    shop = setup_shop(users)
    cid, _it, sess, _c = active_contract(users, shop)
    pay = on(users["cashier"], "2027-03-10").post(f"/contracts/{cid}/payments", {"amount": "20.00", "currency": "USD",
                                                                                  "method": "CASH", "cashier_session_id": sess["id"]})
    assert pay.status_code == 201, pay.text
    t0 = time.perf_counter()
    with SessionLocal() as db:
        for stmt in CLONE.strip().split(";\n"):
            db.execute(text(stmt), {"n": N - 1, "cid": cid})
        db.commit()
        total = db.execute(select(func.count()).select_from(PawnContract).where(PawnContract.status == "ACTIVE")).scalar()
    build = time.perf_counter() - t0
    assert total == N
    with SessionLocal() as db:
        actor = system_actor(db)
        actor.business_date = date(2027, 3, 20)
        t0 = time.perf_counter()
        out = collections.daily_evaluation(db, actor, actor.branch_id, actor.business_date, "MANUAL")
        db.commit()
        elapsed = time.perf_counter() - t0
    print(f"\n{N} active contracts built in {build:.0f} s; daily evaluation {elapsed:.1f} s "
          f"({elapsed / N * 1000:.2f} ms per contract); counts {out['counts']}; integrity differences "
          f"{len(out['integrity']['differences'])}")
    assert not out["integrity"]["differences"]
    assert elapsed <= 600, f"daily evaluation took {elapsed:.0f} s for {N} contracts (target 10 minutes)"
