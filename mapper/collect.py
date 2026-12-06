"""Fetch a provider's site: the home page plus the few pages that matter.

Small businesses put prices on "serviços", phones on "contato" and history on
"sobre", so those links are followed. Pages are cached on disk, which keeps
re-runs cheap and leaves a record of exactly what the model read.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from mapper.model import Page

KEYWORDS = re.compile(r"servi|pre[cç]o|valor|contato|sobre|quem somos|atendimento", re.IGNORECASE)
HEADERS = {"User-Agent": "Mozilla/5.0 (competitor-mapping-agent; research)"}


def page_text(html: str) -> str:
    """All visible text, headers and footers included: a quote can come from anywhere on the page."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return soup.get_text(" ", strip=True)


def interesting_links(html: str, base: str, limit: int = 3) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    host = urlparse(base).netloc
    links = []
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"]).split("#")[0]
        if urlparse(url).netloc == host and KEYWORDS.search(a.get_text(" ") + " " + a["href"]) and url not in links:
            links.append(url)
    return links[:limit]


class WebFetcher:
    def __init__(self, cache: Path = Path(".cache/pages")):
        self.cache = cache
        self.cache.mkdir(parents=True, exist_ok=True)

    def html(self, url: str) -> str:
        path = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".html")
        if path.exists():
            return path.read_text(encoding="utf-8")
        response = requests.get(url, headers=HEADERS, timeout=20)
        response.raise_for_status()
        path.write_text(response.text, encoding="utf-8")
        return response.text

    def site(self, url: str) -> list[Page]:
        home = self.html(url)
        pages = [Page(url, page_text(home))]
        for link in interesting_links(home, url):
            try:
                pages.append(Page(link, page_text(self.html(link))))
            except requests.RequestException:
                continue
        return pages


class LocalFetcher(WebFetcher):
    """Serves the demo's fictional sites from demo/pages/<host><path>.html."""

    def __init__(self, folder: Path):
        self.folder = folder

    def html(self, url: str) -> str:
        parsed = urlparse(url)
        name = parsed.netloc + (parsed.path.rstrip("/").replace("/", "_") or "")
        return (self.folder / f"{name}.html").read_text(encoding="utf-8")
