"""Template placeholders (FR-DOC-001 AC1).

Owner-supplied text blocks may contain {{name}} placeholders from this fixed list only. Substitution is plain text:
the filled block is then rendered through the HTML template's autoescaping, so neither the block nor a value can
inject markup or script. Templates never compute money; values come from posted records.
"""
import re

from app.core.errors import ApiError

PLACEHOLDERS: dict[str, str] = {
    "branch_name": "Shop/branch name",
    "branch_address": "Shop/branch address",
    "branch_phone": "Shop/branch phone",
    "document_number": "Document register number",
    "document_date": "Business date the document was generated",
    "contract_number": "Pawn contract number",
    "ticket_number": "Pawn ticket number",
    "customer_name": "Customer name",
    "principal": "Principal at the start of the current terms",
    "maturity_date": "Current maturity date",
    "grace_end_date": "End of the grace period",
}
PATTERN = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def used(text: str) -> set[str]:
    return set(PATTERN.findall(text or ""))


def validate(field: str, text: str) -> None:
    unknown = sorted(used(text) - PLACEHOLDERS.keys())
    if unknown:
        raise ApiError(422, "VALIDATION_ERROR", f"Unknown placeholder(s) in {field}: {', '.join(unknown)}",
                       errors=[{"field": field, "message": "Allowed: " + ", ".join(PLACEHOLDERS)}], rule_id="FR-DOC-001")
    if "{%" in (text or "") or "{#" in (text or ""):
        raise ApiError(422, "VALIDATION_ERROR", f"{field} may contain only {{{{placeholder}}}} fields, not template code",
                       errors=[{"field": field, "message": "Template statements are not allowed"}], rule_id="FR-DOC-001")


def fill(text: str, values: dict[str, str | None]) -> str:
    """Replace each placeholder with its value as plain text ('—' when the document has no such value)."""
    return PATTERN.sub(lambda m: str(values.get(m.group(1)) or "—"), text or "")
