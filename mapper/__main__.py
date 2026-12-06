"""python -m mapper run CONFIG | demo | apply-review XLSX --config CONFIG"""
import argparse
import json
from pathlib import Path

from mapper import pipeline
from mapper.model import Config

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"


def main() -> None:
    parser = argparse.ArgumentParser(prog="mapper")
    sub = parser.add_subparsers(dest="command", required=True)
    live = sub.add_parser("run", help="live run: Claude with web search, real sites, BrasilAPI")
    live.add_argument("config", type=Path)
    live.add_argument("--out", type=Path, default=Path("outputs"))
    sub.add_parser("demo", help="offline run on fictional businesses with scripted model answers")
    review = sub.add_parser("apply-review", help="fold accept/reject decisions back into the map")
    review.add_argument("xlsx", type=Path)
    review.add_argument("--config", type=Path, default=ROOT / "configs" / "conserto-geladeira-campinas.yaml")
    args = parser.parse_args()

    if args.command == "run":
        from mapper.agent import ClaudeAgent
        from mapper.collect import WebFetcher
        summary = pipeline.run(Config.load(args.config), ClaudeAgent(), WebFetcher(), out=args.out)
    elif args.command == "demo":
        from mapper.agent import ScriptedAgent
        from mapper.collect import LocalFetcher
        registry = lambda url: json.loads((DEMO / "answers" / f"brasilapi_{url.rsplit('/', 1)[-1]}.json")
                                          .read_text(encoding="utf-8"))
        summary = pipeline.run(Config.load(ROOT / "configs" / "conserto-geladeira-campinas.yaml"),
                               ScriptedAgent(DEMO / "answers"), LocalFetcher(DEMO / "pages"),
                               fetch_json=registry, out=ROOT / "outputs", name="demo_conserto_geladeira_campinas")
    else:
        print(f"written {pipeline.apply_review(Config.load(args.config), args.xlsx)}")
        return
    print({k: str(v) for k, v in summary.items()})


if __name__ == "__main__":
    main()
