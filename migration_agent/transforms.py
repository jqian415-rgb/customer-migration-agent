"""The fixed set of value transforms a mapping may use, and target type checks.

A transform returns (value, problem). `problem` is None when the value came
through intact, "blank" when the source held a placeholder such as "n/a", and
otherwise a short reason why information was lost.
"""

from __future__ import annotations

import re
from datetime import date

PLACEHOLDERS = {"", "n/a", "na", "none", "null", "unknown", "-", "tbd"}
COUNTRIES = {
    "us": "US", "usa": "US", "united states": "US", "united states of america": "US",
    "gb": "GB", "uk": "GB", "united kingdom": "GB", "great britain": "GB", "england": "GB",
    "de": "DE", "germany": "DE", "deutschland": "DE", "fr": "FR", "france": "FR",
    "ca": "CA", "canada": "CA", "au": "AU", "australia": "AU", "nl": "NL", "netherlands": "NL",
    "es": "ES", "spain": "ES", "it": "IT", "italy": "IT", "in": "IN", "india": "IN", "jp": "JP", "japan": "JP",
    "ie": "IE", "ireland": "IE", "se": "SE", "sweden": "SE", "br": "BR", "brazil": "BR", "mx": "MX", "mexico": "MX",
}


def _copy(v):
    return v, None


def _lower(v):
    return v.lower(), None


def _money(v):
    m = re.fullmatch(r"[$€£]?\s*([\d,]+(?:\.\d+)?)\s*([kmb]?)", v, re.I)
    if not m:
        return None, "not an amount"
    n = float(m.group(1).replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2).lower()]
    return round(n, 2), None


def _integer(v):
    try:
        return int(v), None
    except ValueError:
        return None, "not a whole number"


def _number(v):
    try:
        return float(v), None
    except ValueError:
        return None, "not a number"


def _iso(y, m, d):
    try:
        return date(int(y), int(m), int(d)).isoformat(), None
    except ValueError:
        return None, "not a valid date"


def _date_iso(v):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
    return _iso(*m.groups()) if m else (None, "not an ISO date")


def _date_slash(v, month_first: bool):
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if not m:
        return _date_iso(v)
    a, b, y = m.groups()
    return _iso(y, a, b) if month_first else _iso(y, b, a)


def _date_flexible(v):
    """ISO or slashed; slashed dates only when the day is over 12, so order is certain."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 and m.group(1) != m.group(2):
        return None, "ambiguous day/month order"
    return _date_slash(v, not (m and int(m.group(1)) > 12))


def _country(v):
    c = COUNTRIES.get(v.lower())
    return (c, None) if c else (None, "unknown country")


def _truncate(v, n):
    return (v, None) if len(v) <= n else (v[:n], f"cut to {n} characters")


TRANSFORMS = {
    "copy": (_copy, "Keep the text as it is."),
    "lowercase": (_lower, "Lower-case the text (use for email addresses)."),
    "to_integer": (_integer, "Whole number."),
    "to_number": (_number, "Plain number; fails on $, K, M."),
    "parse_money": (_money, "Number from text such as $1.2M, 850K or 1,200,000."),
    "date_iso": (_date_iso, "YYYY-MM-DD only; other formats fail."),
    "date_us": (lambda v: _date_slash(v, True), "ISO or MM/DD/YYYY."),
    "date_eu": (lambda v: _date_slash(v, False), "ISO or DD/MM/YYYY."),
    "date_flexible": (_date_flexible, "ISO or slashed dates where the day is over 12; ambiguous ones fail."),
    "country_iso2": (_country, "Country name or code to a 2-letter ISO code."),
    "truncate_255": (lambda v: _truncate(v, 255), "Cut to 255 characters."),
    "truncate_1000": (lambda v: _truncate(v, 1000), "Cut to 1000 characters."),
}


def apply(name: str, raw: str):
    v = (raw or "").strip()
    if v.lower() in PLACEHOLDERS:
        return None, ("blank" if v else None)
    return TRANSFORMS[name][0](v)


def type_error(value, spec: dict) -> str | None:
    """Why `value` does not fit a target field, or None."""
    if value is None:
        return "required field is blank" if spec.get("required") else None
    t = spec["type"]
    if t == "number":
        return None if isinstance(value, (int, float)) else "not a number"
    if t == "integer":
        return None if isinstance(value, int) else "not an integer"
    if not isinstance(value, str):
        return "not text"
    if t == "option":
        return None if value in spec["options"] else "not an allowed option"
    if t == "country_iso2":
        return None if re.fullmatch(r"[A-Z]{2}", value) else "not a 2-letter code"
    if t == "date":
        return None if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else "not a date"
    if t == "email":
        return None if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value) else "not an email"
    if len(value) > spec.get("max_len", 255):
        return f"longer than {spec.get('max_len', 255)} characters"
    return None
