"""Configuration and the records that move through the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

TYPES = {"text", "phone", "cnpj", "list", "money", "integer", "boolean"}


@dataclass
class Attribute:
    name: str
    type: str
    question: str
    layer: str                      # "generic" or "sector"


@dataclass
class Config:
    service: str
    city: str
    state: str
    max_candidates: int
    aggregators: list[str]
    attributes: dict[str, Attribute]

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        attributes = {}
        for layer in ("generic", "sector"):
            for name, spec in raw["catalogue"].get(layer, {}).items():
                if spec["type"] not in TYPES:
                    raise ValueError(f"{name}: unknown type {spec['type']}")
                attributes[name] = Attribute(name, spec["type"], spec["question"], layer)
        m = raw["market"]
        return cls(m["service"], m["city"], m["state"], m.get("max_candidates", 15),
                   [a.lower() for a in raw.get("aggregators", [])], attributes)


@dataclass
class Candidate:
    name: str
    url: str


@dataclass
class Page:
    url: str
    text: str


@dataclass
class Fact:
    company: str
    attribute: str
    value: object
    source_url: str
    quote: str
    normalised: object = None
    status: str = "pending"         # verified, needs_review
    reason: str = ""


@dataclass
class RunLog:
    steps: list[str] = field(default_factory=list)

    def step(self, n: int, name: str, detail: str) -> None:
        line = f"{n}. {name:<20} {detail}"
        self.steps.append(line)
        print(line)
