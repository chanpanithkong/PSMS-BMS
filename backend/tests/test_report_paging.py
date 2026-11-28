"""Report filters, sorting and pagination on the server (FR-RPT-002)."""
import io
from decimal import Decimal

import pytest

from tests.shop import customer, item, on, open_session, setup_shop

DAY = "2027-03-01"


@pytest.fixture()
def shop(users):
    return setup_shop(users)


@pytest.fixture()
def contracts(users, shop):
    sess = open_session(users["cashier"], shop, day=DAY)
    for i, (name, principal) in enumerate([("Sok Dara", "300.00"), ("Chan Vibol", "100.00"), ("Keo Mony", "200.00")]):
        cust = customer(users, name=name, phone=f"01234567{i}", id_number=f"N12345678{i}")
        it = item(users, shop, cust["id"])
        r = users["officer"].post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]],
                                                 "loan_product_id": shop["product_id"], "principal": principal})
        cid = r.json()["id"]
        assert users["officer"].post(f"/contracts/{cid}/submit", {}).json()["status"] == "APPROVED"
        a = on(users["cashier"], DAY).post(f"/contracts/{cid}/activate", {"method": "CASH", "cashier_session_id": sess["id"]})
        assert a.status_code == 201, a.text


def _run(user, **body):
    return on(user, DAY).post("/reports/RPT-01/runs", {"filters": {"as_of": DAY}, **body}, idem=None)


def test_sort_and_page_with_totals_over_the_whole_result(users, contracts):
    r = _run(users["manager"], sort="principal", order="desc", page_size=2)
    assert r.status_code == 200, r.text
    p1 = r.json()
    assert [x["customer"] for x in p1["rows"]] == ["Sok Dara", "Keo Mony"]
    assert p1["row_count"] == 3 and p1["pages"] == 2 and p1["page"] == 1
    assert Decimal(p1["totals"]["principal"]["USD"]) == Decimal("600.00")        # totals are for every row
    p2 = _run(users["manager"], sort="principal", order="desc", page_size=2, page=2).json()
    assert [x["customer"] for x in p2["rows"]] == ["Chan Vibol"]
    asc = _run(users["manager"], sort="principal").json()
    assert [Decimal(x["principal"]) for x in asc["rows"]] == [Decimal("100"), Decimal("200"), Decimal("300")]
    by_name = _run(users["manager"], sort="customer").json()
    assert [x["customer"] for x in by_name["rows"]] == ["Chan Vibol", "Keo Mony", "Sok Dara"]
    beyond = _run(users["manager"], page_size=2, page=9).json()
    assert beyond["page"] == 2 and len(beyond["rows"]) == 1


def test_unknown_sort_column_and_bad_page_size_are_refused(users, contracts):
    r = _run(users["manager"], sort="secret_column")
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "sort", r.text
    assert _run(users["manager"], page_size=5000).status_code == 422
    assert _run(users["manager"], order="sideways").status_code == 422


def test_exports_contain_every_row_in_the_chosen_order(users, contracts):
    from openpyxl import load_workbook
    r = _run(users["manager"], sort="principal", order="desc", page_size=1, format="xlsx")
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content)).active
    text = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    names = [t for t in text if t in ("Sok Dara", "Keo Mony", "Chan Vibol")]
    assert names == ["Sok Dara", "Keo Mony", "Chan Vibol"], text
