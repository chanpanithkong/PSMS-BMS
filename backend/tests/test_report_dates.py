"""Reports group postings by business date, not by the clock (FR-RPT-002, FR-CFG-007 cut-off)."""
import pytest

from tests.shop import active_contract, on, setup_shop


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def test_disbursements_are_reported_on_their_business_date(users, shop):
    cid, _, _, cust = active_contract(users, shop, day="2027-03-01")        # clock date is today; business date 2027-03-01
    run = lambda d: on(users["accountant"], d).post("/reports/RPT-04/runs", {"filters": {"date_from": d, "date_to": d}}, idem=None).json()  # noqa: E731
    rep = run("2027-03-01")
    assert rep["row_count"] == 1 and rep["rows"][0]["date"] == "2027-03-01", rep
    assert run("2027-03-02")["row_count"] == 0
    hist = on(users["manager"], "2027-03-01").post("/reports/RPT-03/runs", {"filters": {"customer_id": cust["id"]}}, idem=None).json()
    assert any(r["event"] == "Disbursement" and r["date"] == "2027-03-01" for r in hist["rows"]), hist
