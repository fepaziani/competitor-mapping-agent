"""The run: configuration to Excel, nine steps, every fact traceable.

    python -m mapper run configs/conserto-geladeira-campinas.yaml   # live, needs ANTHROPIC_API_KEY
    python -m mapper demo                                           # offline, fictional businesses
    python -m mapper apply-review outputs/<file>.xlsx               # after a person fills the review sheet
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from mapper import checks
from mapper.agent import slug
from mapper.model import Config, Fact, Page, RunLog

REGISTRY_URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
REGISTRY_FIELDS = {"razao_social": "legal_name", "data_inicio_atividade": "opened_on",
                   "descricao_situacao_cadastral": "registration_status", "cnae_fiscal_descricao": "main_activity"}


def registry_facts(company: str, cnpj: str, fetch_json) -> list[Fact]:
    """Public data from the federal registry, through BrasilAPI. Verified by source."""
    digits = re.sub(r"\D", "", cnpj)
    url = REGISTRY_URL.format(cnpj=digits)
    data = fetch_json(url)
    facts = []
    for field, attribute in REGISTRY_FIELDS.items():
        if data.get(field):
            facts.append(Fact(company, attribute, data[field], url, str(data[field]),
                              normalised=data[field], status="verified", reason="public registry"))
    return facts


def http_json(url: str) -> dict:
    response = requests.get(url, timeout=20)
    response.raise_for_status()
    return response.json()


def run(cfg: Config, agent, fetcher, fetch_json=http_json, out: Path = Path("outputs"), name: str | None = None) -> dict:
    log = RunLog()
    log.step(1, "configuration", f"{cfg.service} in {cfg.city}: {len(cfg.attributes)} attributes "
             f"({sum(a.layer == 'generic' for a in cfg.attributes.values())} generic, "
             f"{sum(a.layer == 'sector' for a in cfg.attributes.values())} sector)")

    found = agent.discover(cfg)
    log.step(2, "discovery", f"{len(found)} candidates")

    candidates, dropped = checks.dedupe(found, cfg.aggregators)
    log.step(3, "list validation", f"{len(candidates)} kept; dropped: {'; '.join(dropped) or 'none'}")

    pages: dict[str, Page] = {}
    site_pages: dict[str, list[Page]] = {}
    for c in candidates:
        try:
            site_pages[c.name] = fetcher.site(c.url)
        except Exception as exc:          # one unreachable site should not stop the run
            site_pages[c.name] = []
            print(f"   could not fetch {c.url}: {exc}")
        pages.update({p.url.rstrip("/"): p for p in site_pages[c.name]})
    log.step(4, "web collection", f"{len(pages)} pages from {sum(bool(v) for v in site_pages.values())} sites")

    facts: list[Fact] = []
    for c in candidates:
        if site_pages[c.name]:
            facts += agent.extract(cfg, c, site_pages[c.name])
    log.step(5, "extraction", f"{len(facts)} facts, each with a source page and a quote")

    for fact in facts:
        checks.check(fact, pages, cfg.attributes)
    registry = []
    for fact in [f for f in facts if f.attribute == "cnpj" and f.status == "verified"]:
        try:
            registry += registry_facts(fact.company, fact.normalised, fetch_json)
        except Exception as exc:
            print(f"   registry lookup failed for {fact.normalised}: {exc}")
    facts += registry
    n = len({f.company for f in registry})
    log.step(6, "public registry", f"{len(registry)} facts from BrasilAPI for "
             f"{n} compan{'y' if n == 1 else 'ies'} with a valid CNPJ")

    verified = [f for f in facts if f.status == "verified"]
    review = [f for f in facts if f.status != "verified"]
    log.step(7, "automatic checks", f"{len(verified)} verified, {len(review)} sent to review")
    log.step(8, "normalisation", "phones, amounts, CNPJs, yes/no and lists in one format each")

    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name or slug(cfg.service + ' ' + cfg.city)}.xlsx"
    export(cfg, candidates, facts, pages, path, log)
    log.step(9, "output", f"{path.parent.name}/{path.name} (sheets: map, facts, review, sources)")
    (out / f"{path.stem}_log.md").write_text("\n".join(["# Run log", "", *log.steps]) + "\n", encoding="utf-8")
    return {"candidates": len(candidates), "pages": len(pages), "facts": len(facts),
            "verified": len(verified), "review": len(review), "path": path}


def build_map(cfg: Config, companies: list[str], facts: list[Fact]) -> pd.DataFrame:
    columns = list(cfg.attributes) + list(REGISTRY_FIELDS.values())
    table = pd.DataFrame(index=companies, columns=columns, dtype=object)
    for f in facts:
        if f.status == "verified" and f.attribute in columns:
            value = f.normalised
            table.at[f.company, f.attribute] = ", ".join(value) if isinstance(value, list) else value
    table.index.name = "company"
    return table.reset_index()


def export(cfg: Config, candidates, facts: list[Fact], pages: dict[str, Page], path: Path, log: RunLog) -> None:
    facts_df = pd.DataFrame([{
        "company": f.company, "attribute": f.attribute, "value": f.value,
        "normalised": ", ".join(f.normalised) if isinstance(f.normalised, list) else f.normalised,
        "status": f.status, "reason": f.reason, "source_url": f.source_url, "quote": f.quote} for f in facts])
    review_df = facts_df[facts_df["status"] != "verified"].assign(decision="")
    sources_df = pd.DataFrame([{"url": p.url, "characters": len(p.text)} for p in pages.values()])
    with pd.ExcelWriter(path) as writer:
        build_map(cfg, [c.name for c in candidates], facts).to_excel(writer, sheet_name="map", index=False)
        facts_df.to_excel(writer, sheet_name="facts", index=False)
        review_df.to_excel(writer, sheet_name="review", index=False)
        sources_df.to_excel(writer, sheet_name="sources", index=False)
        pd.DataFrame({"step": log.steps, "run_at": datetime.now().isoformat(timespec="seconds")}) \
            .to_excel(writer, sheet_name="log", index=False)


def apply_review(cfg: Config, path: Path) -> Path:
    """Fold a person's accept/reject decisions back into the map."""
    sheets = pd.read_excel(path, sheet_name=None)
    facts = sheets["facts"]
    decisions = sheets["review"].dropna(subset=["decision"])
    for _, row in decisions.iterrows():
        mask = (facts["company"] == row["company"]) & (facts["attribute"] == row["attribute"]) & \
               (facts["quote"] == row["quote"])
        accepted = str(row["decision"]).strip().lower() in {"accept", "aceitar", "ok", "sim"}
        facts.loc[mask, "status"] = "verified" if accepted else "rejected"
        facts.loc[mask, "reason"] = "accepted in review" if accepted else "rejected in review"
    merged = [Fact(r.company, r.attribute, r.value, r.source_url, r.quote,
                   normalised=_renormalise(cfg, r.attribute, r.value, r.normalised), status=r.status)
              for r in facts.itertuples()]
    sheets["map"] = build_map(cfg, list(sheets["map"]["company"]), merged)
    sheets["facts"] = facts
    sheets["review"] = facts[facts["status"].isin(["needs_review"])].assign(decision="")
    reviewed = path.with_name(path.stem + "_reviewed.xlsx")
    with pd.ExcelWriter(reviewed) as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    return reviewed


def _renormalise(cfg: Config, attribute: str, value, normalised):
    if isinstance(normalised, str) and normalised.strip():
        return normalised
    if isinstance(normalised, (int, float)) and not pd.isna(normalised):
        return normalised
    attr = cfg.attributes.get(attribute)
    try:
        return checks.normalise(attr.type, value) if attr else value
    except ValueError:
        return value
