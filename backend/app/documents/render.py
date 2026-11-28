"""HTML → PDF rendering (WeasyPrint, HarfBuzz shaping for Khmer) and Code 128 barcodes."""
import io
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATE_DIR = Path(__file__).parent / "templates"
env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=select_autoescape(["html"]))


class PdfEngineUnavailable(RuntimeError):
    pass


def barcode_svg(value: str) -> bytes:
    """FR-DOC-002 / FR-ITM-011: barcode encodes only the given number."""
    import barcode
    from barcode.writer import SVGWriter
    buf = io.BytesIO()
    barcode.get("code128", value, writer=SVGWriter()).write(buf, options={"module_height": 10, "font_size": 8,
                                                                          "text_distance": 3, "quiet_zone": 2})
    return buf.getvalue()


def render_html(template: str, **ctx) -> str:
    return env.get_template(template).render(**ctx)


def render_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML
    except Exception as exc:  # pragma: no cover - depends on native libraries
        raise PdfEngineUnavailable(f"WeasyPrint is not available: {exc}") from exc
    return HTML(string=html, base_url=str(TEMPLATE_DIR)).write_pdf()
