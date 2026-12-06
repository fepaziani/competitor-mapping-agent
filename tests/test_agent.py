"""ClaudeAgent against a fake client: the request it sends and how it reads the reply."""
from types import SimpleNamespace as NS

from mapper.agent import ClaudeAgent
from mapper.model import Candidate, Config, Page
from pathlib import Path

CFG = Config.load(Path(__file__).resolve().parents[1] / "configs/conserto-geladeira-campinas.yaml")


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.replies.pop(0)


def tool_call(name, payload, stop="tool_use"):
    return NS(stop_reason=stop, content=[NS(type="tool_use", name=name, input=payload)])


def test_discover_uses_web_search_and_follows_a_paused_turn():
    client = FakeClient([NS(stop_reason="pause_turn", content=[NS(type="text", text="searching")]),
                         tool_call("report_candidates", {"candidates": [{"name": "A", "url": "https://a.example/"}]})])
    found = ClaudeAgent(client).discover(CFG)
    assert [c.url for c in found] == ["https://a.example/"]
    tools = client.calls[0]["tools"]
    assert tools[0]["name"] == "web_search" and tools[1]["name"] == "report_candidates"
    assert len(client.calls) == 2


def test_extract_forces_the_fact_tool_and_asks_for_quotes():
    reply = tool_call("record_facts", {"facts": [
        {"attribute": "phone", "value": "(19) 99876-5432", "source_url": "https://a.example/", "quote": "WhatsApp: (19) 99876-5432"}]})
    client = FakeClient([reply])
    facts = ClaudeAgent(client).extract(CFG, Candidate("A", "https://a.example/"), [Page("https://a.example/", "WhatsApp: (19) 99876-5432")])
    call = client.calls[0]
    assert call["tool_choice"] == {"type": "tool", "name": "record_facts"}
    assert "Copy the quote exactly" in call["messages"][0]["content"]
    assert facts[0].attribute == "phone" and facts[0].quote.startswith("WhatsApp")
