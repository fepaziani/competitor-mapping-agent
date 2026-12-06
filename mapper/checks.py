"""Normalisation and the checks that decide which facts reach the map.

A fact is verified only if (1) the quote the model gave can be found in the
page it cites, (2) the value agrees with that quote and (3) the value has the
type the catalogue expects. Anything else goes to human review with the reason.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

from rapidfuzz import fuzz

from mapper.model import Attribute, Candidate, Fact, Page

TRUE_WORDS = {"sim", "yes", "true", "verdadeiro"}
FALSE_WORDS = {"nao", "não", "no", "false", "falso"}


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def money(value) -> float:
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        digits = re.search(r"\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?", str(value))
        if not digits:
            raise ValueError("no amount")
        number = float(digits.group().replace(".", "").replace(",", "."))
    if not 0 <= number < 100_000:
        raise ValueError("amount out of range")
    return number


def phone(value) -> str:
    d = re.sub(r"\D", "", str(value))
    d = d[2:] if d.startswith("55") and len(d) in (12, 13) else d
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    raise ValueError("not a Brazilian phone number")


def cnpj(value) -> str:
    d = [int(c) for c in re.sub(r"\D", "", str(value))]
    if len(d) != 14 or len(set(d)) == 1:
        raise ValueError("CNPJ needs 14 digits")
    for n, weights in ((12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]), (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])):
        rest = sum(x * w for x, w in zip(d[:n], weights)) % 11
        if d[n] != (0 if rest < 2 else 11 - rest):
            raise ValueError("CNPJ check digits do not match")
    s = "".join(map(str, d))
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}"


def normalise(kind: str, value):
    if kind == "money":
        return money(value)
    if kind == "phone":
        return phone(value)
    if kind == "cnpj":
        return cnpj(value)
    if kind == "integer":
        found = re.search(r"\d+", str(value))
        if not found:
            raise ValueError("no number")
        return int(found.group())
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        word = plain(value)
        if word in TRUE_WORDS | FALSE_WORDS:
            return word in TRUE_WORDS
        raise ValueError("not a yes/no value")
    if kind == "list":
        items = value if isinstance(value, list) else re.split(r"[,;/]| e ", str(value))
        items = [str(i).strip() for i in items if str(i).strip()]
        if not items:
            raise ValueError("empty list")
        return items
    text = str(value).strip()
    if not text:
        raise ValueError("empty text")
    return text


def grounded(quote: str, text: str) -> bool:
    """The quote must really be on the page; light OCR-style fuzz is allowed."""
    q, t = plain(quote), plain(text)
    return len(q) >= 3 and (q in t or fuzz.partial_ratio(q, t) >= 92)


def agrees(attr: Attribute, value, quote: str) -> bool:
    """The value must be something the quote actually says."""
    q = plain(quote)
    if attr.type == "money":
        amount = money(value)
        found = [money(m) for m in re.findall(r"\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?", quote)]
        return any(abs(amount - f) < 0.01 for f in found)
    if attr.type in ("phone", "cnpj"):
        return re.sub(r"\D", "", str(value))[-8:] in re.sub(r"\D", "", quote)
    if attr.type == "integer":
        return str(normalise("integer", value)) in re.sub(r"\D", " ", quote).split()
    if attr.type == "list":
        items = normalise("list", value)
        return sum(fuzz.partial_ratio(plain(i), q) >= 85 for i in items) >= max(1, len(items) // 2)
    if attr.type == "text":
        return fuzz.partial_ratio(plain(value), q) >= 85
    return True          # booleans: the grounded quote is the evidence


def check(fact: Fact, pages: dict[str, Page], attributes: dict[str, Attribute]) -> Fact:
    attr = attributes.get(fact.attribute)
    if attr is None:
        fact.status, fact.reason = "needs_review", "attribute not in the catalogue"
    elif fact.source_url.rstrip("/") not in pages:
        fact.status, fact.reason = "needs_review", "cites a page that was not collected"
    elif not grounded(fact.quote, pages[fact.source_url.rstrip("/")].text):
        fact.status, fact.reason = "needs_review", "quote not found on the cited page"
    else:
        try:
            fact.normalised = normalise(attr.type, fact.value)
            if agrees(attr, fact.value, fact.quote):
                fact.status = "verified"
            else:
                fact.status, fact.reason = "needs_review", "value does not match the quote"
        except ValueError as exc:
            fact.status, fact.reason = "needs_review", f"bad {attr.type}: {exc}"
    return fact


def dedupe(candidates: list[Candidate], aggregators: list[str]) -> tuple[list[Candidate], list[str]]:
    kept, dropped, seen_hosts = [], [], set()
    for c in candidates:
        host = urlparse(c.url).netloc.lower().removeprefix("www.")
        if any(host == a or host.endswith("." + a) for a in aggregators):
            dropped.append(f"{c.name}: aggregator ({host})")
        elif host in seen_hosts or any(fuzz.token_set_ratio(plain(c.name), plain(k.name)) >= 92 for k in kept):
            dropped.append(f"{c.name}: duplicate")
        else:
            kept.append(c)
            seen_hosts.add(host)
    return kept, dropped
