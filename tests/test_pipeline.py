import json
from pathlib import Path

import pandas as pd

from mapper import pipeline
from mapper.agent import ScriptedAgent
from mapper.collect import LocalFetcher
from mapper.model import Config

ROOT = Path(__file__).resolve().parents[1]


def run_demo(tmp_path):
    registry = lambda url: json.loads((ROOT / "demo/answers" / f"brasilapi_{url.rsplit('/', 1)[-1]}.json").read_text())
    return pipeline.run(Config.load(ROOT / "configs/conserto-geladeira-campinas.yaml"),
                        ScriptedAgent(ROOT / "demo/answers"), LocalFetcher(ROOT / "demo/pages"),
                        fetch_json=registry, out=tmp_path, name="demo")


def test_demo_run_catches_the_planted_mistakes(tmp_path):
    summary = run_demo(tmp_path)
    assert (summary["candidates"], summary["pages"], summary["facts"]) == (4, 8, 34)
    review = pd.read_excel(summary["path"], sheet_name="review")
    reasons = dict(zip(review["company"] + "/" + review["attribute"], review["reason"]))
    assert reasons == {
        "Frio Certo Consertos/emergency_24h": "quote not found on the cited page",       # invented
        "TecFrio Campinas/visit_fee_brl": "value does not match the quote",               # wrong value
        "Geladeira Fácil Assistência Técnica/warranty_days": "value does not match the quote",  # 6 months -> 180 days
    }


def test_review_decisions_reach_the_map(tmp_path):
    path = run_demo(tmp_path)["path"]
    sheets = pd.read_excel(path, sheet_name=None)
    sheets["review"]["decision"] = ["accept" if a == "warranty_days" else "reject" for a in sheets["review"]["attribute"]]
    with pd.ExcelWriter(path) as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    reviewed = pipeline.apply_review(Config.load(ROOT / "configs/conserto-geladeira-campinas.yaml"), path)
    table = pd.read_excel(reviewed, sheet_name="map").set_index("company")
    assert table.loc["Geladeira Fácil Assistência Técnica", "warranty_days"] == 180
    assert pd.isna(table.loc["Frio Certo Consertos", "emergency_24h"])


def test_both_configs_load():
    for path in (ROOT / "configs").glob("*.yaml"):
        cfg = Config.load(path)
        assert {"name", "phone", "visit_fee_brl"} <= set(cfg.attributes)
