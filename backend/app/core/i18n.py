"""Khmer text for documents (FR-DOC-010). English is the source language: `tr("Customer", "km")` returns the Khmer
text when a translation exists, otherwise the English text, so a missing entry can never break a document.

Keys may contain `{}` for values (matching the f-strings that build them); the Khmer side numbers them `{0}`, `{1}` …
so the word order can differ. Values that are status codes are shown by their Khmer label.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parent.parent / "locales" / "km.json"


@lru_cache
def _catalogue() -> tuple[dict[str, str], list[tuple[re.Pattern, str]]]:
    data: dict[str, str] = json.loads(CATALOGUE.read_text(encoding="utf-8")) if CATALOGUE.exists() else {}
    pats = sorted((k for k in data if "{}" in k), key=lambda k: -len(k.replace("{}", "")))
    compiled = [(re.compile("^" + r"([\s\S]*?)".join(re.escape(p) for p in k.split("{}")) + "$"), data[k]) for k in pats]
    return data, compiled


def _part(v: str, data: dict[str, str]) -> str:
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", v):
        return data.get(v.lower().replace("_", " ").capitalize(), v)
    return tr(v, "km")


def tr(text, lang: str = "en"):
    """Translate one display string; anything that is not a string is returned as it is."""
    if lang != "km" or not isinstance(text, str) or not text:
        return text
    data, compiled = _catalogue()
    if text in data:
        return data[text]
    for rx, km in compiled:
        m = rx.match(text)
        if m:
            return re.sub(r"\{(\d+)\}", lambda g: _part(m.group(int(g.group(1)) + 1), data), km)
    return text
