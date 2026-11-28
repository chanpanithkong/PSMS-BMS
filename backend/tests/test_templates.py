"""Document template management (FR-DOC-001): placeholders, logo, owner-supplied legal text and preview."""
import io

from sqlalchemy import func, select

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _draft(user, **kw):
    body = {"doc_type": "CONTRACT", "language": "en", "title": "Pawn Contract",
            "legal_text": "Agreement {{contract_number}} between {{branch_name}} and {{customer_name}}. Due {{maturity_date}}.",
            "footer_text": "Ref {{document_number}}"} | kw
    return user.post("/document-templates", body)


def _doc_count():
    from app.core.db import SessionLocal
    from app.models.system import DocumentRecord
    with SessionLocal() as db:
        return db.execute(select(func.count()).select_from(DocumentRecord)).scalar()


def test_only_known_placeholders_and_no_template_code(users):
    m = users["manager"]
    r = _draft(m, legal_text="Pay {{customer_balance}} now")
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "legal_text", r.text
    assert _draft(m, footer_text="{% for x in y %}{{ x }}{% endfor %}").status_code == 422
    ok = _draft(m)
    assert ok.status_code == 201, ok.text
    assert ok.json()["placeholders_used"] == ["branch_name", "contract_number", "customer_name", "document_number", "maturity_date"]
    names = [p["name"] for p in m.get("/document-templates/placeholders").json()]
    assert "contract_number" in names and "customer_balance" not in names


def test_preview_fills_placeholders_escapes_text_and_stores_nothing(users):
    m = users["manager"]
    t = _draft(m, legal_text="Terms for {{contract_number}} <script>alert(1)</script> & {{customer_name}}").json()
    before = _doc_count()
    r = m.get(f"/document-templates/{t['id']}/preview")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]          # no script can run
    html = r.text
    assert "PC-01-SPECIMEN" in html and "Specimen Customer" in html and "SPECIMEN" in html
    assert "<script>" not in html and "&lt;script&gt;" in html and "&amp;" in html         # placeholders and text escaped
    assert "Owner-supplied terms" in html and f"template version {t['version']}" in html
    assert "{{" not in html
    assert _doc_count() == before                                                        # nothing registered
    pdf = m.get(f"/document-templates/{t['id']}/preview", params={"format": "pdf"})
    assert pdf.status_code in (200, 503), pdf.text                                         # 503 where WeasyPrint is absent
    if pdf.status_code == 200:
        assert pdf.content.startswith(b"%PDF")


def test_logo_only_on_own_draft_and_only_images(users):
    m, m2, admin = users["manager"], users["manager2"], users["admin"]
    t = _draft(m).json()

    def upload(user, data, name="logo.png"):
        return user.c.post(f"/api/v1/document-templates/{t['id']}/logo", files={"file": (name, io.BytesIO(data), "image/png")},
                           headers=user._headers("POST", None, None))
    assert upload(m2, PNG).status_code == 403                       # not the author
    assert upload(m, b"%PDF-1.4 not an image", "x.png").status_code == 415
    r = upload(m, PNG)
    assert r.status_code == 200 and r.json()["has_logo"] is True, r.text
    assert 'src="data:image/png;base64,' in m.get(f"/document-templates/{t['id']}/preview").text
    assert m.post(f"/document-templates/{t['id']}/activate").status_code == 403    # author cannot activate own draft
    assert admin.post(f"/document-templates/{t['id']}/activate").status_code == 200
    assert upload(m, PNG).status_code == 409                        # active versions never change
