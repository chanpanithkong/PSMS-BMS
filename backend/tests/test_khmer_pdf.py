"""Khmer PDF reference test (FR-DOC-010): a Khmer contract laid out by WeasyPrint uses Khmer OS Battambang for the
Khmer text, has no missing glyphs (no empty boxes) and fits one A4 page. Needs
WeasyPrint with Pango/HarfBuzz — run inside the backend image (skipped elsewhere):

    docker compose run --rm --no-deps -v ./backend/tests:/app/tests:ro backend sh -c       "pip install -q --target /tmp/pt 'pytest>=8,<9' && PYTHONPATH=/tmp/pt:/app python -m pytest -p no:cacheprovider --noconftest tests/test_khmer_pdf.py"

The human reference rendering is docs/reference/km-contract-specimen.png.
"""
import re
from types import SimpleNamespace

import pytest

weasyprint = pytest.importorskip("weasyprint")

from app.documents import service as doc_svc  # noqa: E402

KHMER = re.compile(r"[ក-៿]")


def _contract_html(lang: str) -> str:
    tpl = SimpleNamespace(title="កិច្ចសន្យាបញ្ចាំ" if lang == "km" else "Pawn Contract", version=1, doc_type="CONTRACT",
                          language=lang, logo_file_id=None,
                          legal_text="[លក្ខខណ្ឌផ្លូវច្បាប់ដែលផ្ដល់ដោយម្ចាស់ហាង — អត្ថបទគំរូ]" if lang == "km" else "[Owner terms]",
                          footer_text="")
    sections = [{"title": "Parties", "kv": [("Customer", "សុខ ដារ៉ា / Sok Dara"), ("Phone", "012 345 678")]},
                {"title": "Loan terms", "kv": [("Principal", "500.00 USD"), ("Maturity date", "2027-03-31"),
                                               ("Grace period ends", "2027-04-07"), ("Early redemption", "Yes")]},
                {"title": "Pledged items", "table": {"headers": ["Item no.", "Description", "Collateral value"],
                                                     "rows": [["IT-01-1", "ខ្សែកមាស 24k ទម្ងន់ 12.5 ក្រាម", "700.00 USD"]],
                                                     "numeric": [2]}}]
    branch = {"name": "ហាងបញ្ចាំគំរូ", "address": "ភ្នំពេញ", "phone": "023 000 000", "code": "01"}
    return doc_svc.layout(None, tpl, branch=branch, number="DOC-01-TEST", values={}, title=None, sections=sections,
                          signatures=["Customer signature", "Loan officer"], barcode=None, language=lang, page_size="A4",
                          stamp=None, illustrative=False)


def _render(html: str):
    doc = weasyprint.HTML(string=html).render()
    doc.write_pdf()                                    # fonts are collected while the PDF is written
    return doc


def test_khmer_contract_uses_khmer_font_without_missing_glyphs():
    html = _contract_html("km")
    assert '<html lang="km">' in html
    for heading in ("ភាគី", "លក្ខខណ្ឌប្រាក់កម្ចី", "ទ្រព្យបញ្ចាំ", "ហត្ថលេខាអតិថិជន", "ប្រាក់ដើម"):
        assert heading in html, heading
    doc = _render(html)
    assert len(doc.pages) == 1
    fonts = list(doc.fonts.values())
    khmer_fonts = [f for f in fonts if "Khmer" in (f.family or "") and any(KHMER.search(t or "") for t in f.to_unicode.values())]
    assert khmer_fonts, [f.family for f in fonts]
    for f in fonts:
        assert 0 not in f.to_unicode, f"{f.family}: missing glyphs drawn as empty boxes"
        assert not f.missing, f"{f.family}: {f.missing}"
    assert any(f.family == "Khmer OS Battambang" for f in khmer_fonts), [f.family for f in fonts]   # the shop's Khmer font
    drawn = "".join(t for f in fonts for t in f.to_unicode.values())
    assert "5" in drawn and "U" in drawn                 # amounts and codes are drawn too


def test_english_contract_needs_no_khmer_font_except_for_khmer_names():
    doc = _render(_contract_html("en").replace("សុខ ដារ៉ា / ", "").replace("ខ្សែកមាស 24k ទម្ងន់ 12.5 ក្រាម", "Gold chain")
                  .replace("ហាងបញ្ចាំគំរូ", "Demo Shop").replace("ភ្នំពេញ", "Phnom Penh"))
    assert len(doc.pages) == 1
    assert all("Khmer" not in (f.family or "") for f in doc.fonts.values())
    assert all(0 not in f.to_unicode for f in doc.fonts.values())
