"""Version one of the English counter document templates."""
import base64
from html import escape
from unicodedata import normalize

TITLES = {"CONTRACT": "Pawn contract", "TICKET": "Pawn ticket",
          "RECEIPT": "Payment receipt", "RENEWAL": "Renewal agreement",
          "RELEASE": "Redemption receipt"}


def html_document(kind, number, fields, barcode_svg=None):
    def safe(value):
        return escape(normalize("NFC", str(value)))

    rows = "".join(f"<tr><th>{safe(key)}</th><td>{safe(value)}</td></tr>" for key, value in fields.items())
    bar = ""
    if barcode_svg:
        encoded = base64.b64encode(barcode_svg).decode("ascii")
        bar = f'<img alt="Pawn ticket barcode" src="data:image/svg+xml;base64,{encoded}">'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><style>
    @page {{ size: {"A4" if kind == "CONTRACT" else "A5"}; margin: 16mm; }}
    body {{ font: 11pt sans-serif; color: #182b37 }} h1 {{font-size: 21pt}}
    th, td {{ padding: 6pt; border-bottom: 1px solid #ccc; text-align: left; overflow-wrap:anywhere }}
    th {{width: 40%}} table {{border-collapse: collapse; width: 100%}} img {{max-width:100%}}
    </style><p>PSMS-BMS</p><h1>{TITLES[kind]}</h1><p>{safe(number)}</p><table>{rows}</table>{bar}</html>"""


def render_pdf(kind, number, fields):
    from weasyprint import HTML
    barcode_svg = None
    if kind == "TICKET":
        from barcode import Code128
        barcode_svg = Code128(fields["Ticket number"]).render()
    return HTML(string=html_document(kind, number, fields, barcode_svg)).write_pdf()
