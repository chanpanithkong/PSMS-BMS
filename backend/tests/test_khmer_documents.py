"""Khmer documents (FR-DOC-010): documents follow the customer's preferred language, with Khmer headings, labels,
table headers and signature captions from the Khmer template; recorded values (numbers, names, amounts) are unchanged."""
from sqlalchemy import text

from app.core.db import SessionLocal
from app.core.i18n import tr
from app.documents import service as doc_svc
from app.worker import system_actor
from tests.shop import active_contract, setup_shop


def test_catalogue_translates_labels_templates_and_codes():
    assert tr("Customer", "km") == "អតិថិជន"
    assert tr("Payment Receipt RCP-01-2027-00001", "km") == "បង្កាន់ដៃបង់ប្រាក់ RCP-01-2027-00001"
    assert tr("Customer", "en") == "Customer"
    assert tr("Words with no entry", "km") == "Words with no entry"
    assert tr(None, "km") is None


def test_khmer_template_is_seeded_and_previews_in_khmer(users):
    m = users["manager"]
    tpls = m.get("/document-templates").json()
    km = next(t for t in tpls if t["doc_type"] == "CONTRACT" and t["language"] == "km" and t["status"] == "ACTIVE")
    html = m.get(f"/document-templates/{km['id']}/preview").text
    assert '<html lang="km">' in html
    assert "កិច្ចសន្យាបញ្ចាំ" in html                        # template title
    assert "ព័ត៌មានលម្អិតគំរូ" in html and "លេខទ្រព្យ" in html  # section heading and table header
    assert "លក្ខខណ្ឌផ្ដល់ដោយម្ចាស់ហាង" in html                 # owner-supplied terms caption
    assert "PC-01-SPECIMEN" in html                          # values unchanged


def test_documents_follow_the_customers_language(users, monkeypatch):
    shop = setup_shop(users)
    cid, _it, _sess, cust = active_contract(users, shop)
    pages = []
    monkeypatch.setattr(doc_svc, "render_pdf", lambda html: pages.append(html) or b"%PDF-1.4 test")
    with SessionLocal() as db:
        uid = db.execute(text("SELECT id FROM users WHERE username = 'cashier'")).scalar_one()
        actor = system_actor(db, str(uid))
        en = doc_svc.contract_docs(db, actor, cid)
        assert {d.language for d in en} == {"en"} and "Pawn Contract" in pages[0] and "Customer signature" in pages[0]
        db.execute(text("UPDATE customers SET preferred_language = 'km' WHERE id = :i"), {"i": cust["id"]})
        pages.clear()
        km = doc_svc.contract_docs(db, actor, cid)
        assert {d.language for d in km} == {"km"}
        contract = pages[0]
        assert '<html lang="km">' in contract
        assert "កិច្ចសន្យាបញ្ចាំ" in contract and "ហត្ថលេខាអតិថិជន" in contract and "ប្រាក់ដើម" in contract
        assert "Customer signature" not in contract
        # a reprint keeps the language of the original even if the customer changes preference later
        db.execute(text("UPDATE customers SET preferred_language = 'en' WHERE id = :i"), {"i": cust["id"]})
        pages.clear()
        rec = doc_svc.generate(db, actor, "TICKET", branch_id=actor.branch_id, contract_id=cid, title="Pawn Ticket X",
                               sections=[], snapshot={}, original=km[0])
        assert rec.language == "km" and "សំបុត្របញ្ចាំ X" in pages[0]
        db.rollback()
