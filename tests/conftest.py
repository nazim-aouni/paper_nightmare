import json
import random

import pytest

from paper_nightmare import pipeline, providers, related
from paper_nightmare.config import models
from paper_nightmare.providers import Reply
from paper_nightmare.store import Store
from paper_nightmare.venues import all_venues

PAPER = """A Study of Widgets

Abstract. We show that widgets improve accuracy by 12 percent on every benchmark we tried.

1 Introduction
Widgets are small modules that can be added to any network. """ + "We describe how they are built and tested. " * 60 + """

4 Experiments
We run each experiment with a single random seed. The baseline uses default hyperparameters.

References
[1] Someone. Earlier widgets. 2020.
"""


def sample(schema: dict, rng: random.Random):
    """Make a value that fits a JSON schema."""
    if "enum" in schema:
        return rng.choice(schema["enum"])
    kind = schema["type"]
    if kind == "object":
        return {k: sample(v, rng) for k, v in schema["properties"].items()}
    if kind == "array":
        low = schema.get("minItems", 0)
        return [sample(schema["items"], rng) for _ in range(max(low, min(2, schema.get("maxItems", 2))))]
    if kind == "integer":
        return rng.randint(schema["minimum"], schema["maximum"])
    return "some text"


class FakeModel:
    """Stands in for every provider and records the requests."""

    def __init__(self):
        self.requests = []
        self.fail = {}  # text in the prompt -> exception
        self.rng = random.Random(0)

    def __call__(self, model, request):
        self.requests.append((model.id, request))
        for text, error in list(self.fail.items()):
            if text in request.prompt:
                raise error
        data = sample(request.schema, self.rng)
        for finding in data.get("critical_weaknesses", []):
            finding["quote"] = "We run each experiment with a single random seed."
        for key in ("checks", "responses"):
            if key in data:
                item = request.schema["properties"][key]["items"]["properties"]
                data[key] = [{**sample({"type": "object", "properties": item}, self.rng), "id": i} for i in item["id"]["enum"]]
        return Reply(json.loads(json.dumps(data)), model.name, 1000, 800, 100, 0.01, 0.1)


@pytest.fixture
def fake(monkeypatch):
    model = FakeModel()
    usable = [m for m in models().values() if m.provider in ("claude-code", "gemini")]
    monkeypatch.setattr(pipeline, "complete", model)
    monkeypatch.setattr(pipeline, "usable_models", lambda: usable)
    monkeypatch.setattr(related, "search", lambda queries, title, until: (
        [{"title": "Earlier widgets", "date": "2020-01-01", "url": "https://example.org/1", "abstract": "Widgets."}],
        {"OpenAlex": 1}))
    monkeypatch.setattr(providers, "_operator_emails", lambda: ["person@example.org"])
    return model


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data")


@pytest.fixture
def paper(tmp_path):
    path = tmp_path / "draft.txt"
    path.write_text(PAPER, encoding="utf-8")
    return path


@pytest.fixture
def venues():
    return all_venues()
