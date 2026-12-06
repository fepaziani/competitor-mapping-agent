"""The two jobs Claude does: find providers, and read their sites into facts.

Discovery lets Claude search the web (Anthropic's server-side web search
tool) and hand back a structured list through a `report_candidates` tool.
Extraction gives it the collected page texts and the catalogue and forces a
`record_facts` call, where every fact must carry the page URL and a verbatim
quote. The quote is what the checks use to catch invented facts.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from mapper.model import Candidate, Config, Fact, Page

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
WEB_SEARCH_TOOL = os.getenv("ANTHROPIC_WEB_SEARCH_TOOL", "web_search_20250305")

REPORT_CANDIDATES = {
    "name": "report_candidates",
    "description": "Report the providers found, one entry per business, with its own website.",
    "input_schema": {"type": "object", "properties": {"candidates": {"type": "array", "items": {
        "type": "object", "properties": {"name": {"type": "string"}, "url": {"type": "string"}},
        "required": ["name", "url"]}}}, "required": ["candidates"]},
}
RECORD_FACTS = {
    "name": "record_facts",
    "description": "Record what the pages say about this business. Omit anything the pages do not state.",
    "input_schema": {"type": "object", "properties": {"facts": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "attribute": {"type": "string"},
            "value": {"description": "The value, in the attribute's type."},
            "source_url": {"type": "string", "description": "URL of the page that states it."},
            "quote": {"type": "string", "description": "Exact words copied from that page that state it."},
        },
        "required": ["attribute", "value", "source_url", "quote"]}}}, "required": ["facts"]},
}


def _tool_input(response, name: str) -> dict:
    for block in response.content:
        if block.type == "tool_use" and block.name == name:
            return block.input
    raise RuntimeError(f"the model did not call {name}")


class ClaudeAgent:
    def __init__(self, client=None, model: str = MODEL):
        if client is None:
            from anthropic import Anthropic
            client = Anthropic()
        self.client, self.model = client, model

    def discover(self, cfg: Config) -> list[Candidate]:
        prompt = (f"Find up to {cfg.max_candidates} businesses that offer {cfg.service} in {cfg.city}, {cfg.state}, "
                  "Brazil. Search in Portuguese. Prefer each business's own website; skip marketplaces and "
                  "directories. When done, call report_candidates.")
        messages = [{"role": "user", "content": prompt}]
        tools = [{"type": WEB_SEARCH_TOOL, "name": "web_search", "max_uses": 8,
                  "user_location": {"type": "approximate", "city": cfg.city, "country": "BR"}}, REPORT_CANDIDATES]
        for _ in range(4):        # the server may pause a long search turn; continue it
            response = self.client.messages.create(model=self.model, max_tokens=4096, tools=tools, messages=messages)
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
        found = _tool_input(response, "report_candidates")["candidates"]
        return [Candidate(c["name"].strip(), c["url"].strip()) for c in found][:cfg.max_candidates]

    def extract(self, cfg: Config, candidate: Candidate, pages: list[Page]) -> list[Fact]:
        catalogue = "\n".join(f"- {a.name} ({a.type}): {a.question}" for a in cfg.attributes.values())
        sources = "\n\n".join(f"<page url=\"{p.url}\">\n{p.text[:12000]}\n</page>" for p in pages)
        prompt = (f"Business: {candidate.name} ({candidate.url}). Market: {cfg.service} in {cfg.city}.\n\n"
                  f"Attributes to fill:\n{catalogue}\n\nPages:\n{sources}\n\n"
                  "Call record_facts with every attribute the pages state. Copy the quote exactly from the page; "
                  "do not infer, convert or guess.")
        response = self.client.messages.create(
            model=self.model, max_tokens=4096, tools=[RECORD_FACTS],
            tool_choice={"type": "tool", "name": "record_facts"},
            messages=[{"role": "user", "content": prompt}])
        return [Fact(candidate.name, f["attribute"], f["value"], f["source_url"], f["quote"])
                for f in _tool_input(response, "record_facts")["facts"]]


def slug(name: str) -> str:
    import unicodedata
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


class ScriptedAgent:
    """Replays scripted answers from a folder: the offline demo and the tests use it."""

    def __init__(self, folder: Path):
        self.folder = folder

    def discover(self, cfg: Config) -> list[Candidate]:
        data = json.loads((self.folder / "discovery.json").read_text(encoding="utf-8"))
        return [Candidate(c["name"], c["url"]) for c in data]

    def extract(self, cfg: Config, candidate: Candidate, pages: list[Page]) -> list[Fact]:
        data = json.loads((self.folder / f"facts_{slug(candidate.name)}.json").read_text(encoding="utf-8"))
        return [Fact(candidate.name, f["attribute"], f["value"], f["source_url"], f["quote"]) for f in data]
