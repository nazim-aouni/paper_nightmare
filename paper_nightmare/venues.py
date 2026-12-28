"""Load and check the venue files (Markdown with a YAML header)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import frontmatter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import VENUES


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    min: int | None = None
    max: int | None = None
    options: list[str] | None = None  # best first
    levels: dict[int, str] = {}

    @model_validator(mode="after")
    def _numeric_or_options(self):
        if bool(self.options) == (self.min is not None and self.max is not None):
            raise ValueError("a score needs either min and max, or options")
        return self

    def schema(self) -> dict:
        if self.options:
            return {"type": "string", "enum": self.options}
        return {"type": "integer", "minimum": self.min, "maximum": self.max}

    def position(self, value) -> float:
        """Place a value between 0 (worst) and 1 (best)."""
        if self.options:
            return 1 - self.options.index(value) / (len(self.options) - 1)
        return (value - self.min) / (self.max - self.min)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["percentile", "criteria"]
    verdicts: list[str]
    positive: str
    negative: str
    accept_rate: float | None = Field(None, gt=0, lt=1)
    accept_rate_note: str = ""
    tiers: dict[str, float] = {}

    @model_validator(mode="after")
    def _consistent(self):
        if self.method == "percentile" and not self.accept_rate:
            raise ValueError("the percentile method needs accept_rate")
        if not {self.positive, self.negative, *self.tiers} <= set(self.verdicts):
            raise ValueError("positive, negative and tiers must be in verdicts")
        return self


class Format(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_pages: int | None = None
    anonymous: bool = True
    required_sections: dict[str, str] = {}  # name: pattern to look for
    uncounted_sections: str = ""  # pattern of headings that end the counted text


class Variant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    rules: str = ""


class Venue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    full_name: str
    kind: Literal["conference", "journal"]
    checked: str
    sources: list[str]
    reviewers: int = Field(ge=1, le=6)
    rebuttal: bool
    decider: str
    text_fields: dict[str, str]
    scores: dict[str, Score]
    overall: str
    decision: Decision
    format: Format
    tracks: dict[str, Variant]
    types: dict[str, Variant] = {}
    body: str

    @model_validator(mode="after")
    def _overall_exists(self):
        if self.overall not in self.scores:
            raise ValueError("overall must name one of the scores")
        return self

    def section(self, title: str) -> str:
        match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", self.body, re.DOTALL | re.MULTILINE)
        return match.group(1).strip() if match else ""

    def rules_for(self, track: str, paper_type: str | None) -> str:
        """Everything a reviewer needs to know about this venue. Format rules are left out on purpose."""
        parts = [f"Venue: {self.name} ({self.full_name})",
                 "What this venue values:\n" + self.section("What this venue values"),
                 "What each score means:\n" + self.section("What each score means")]
        rejected = self.section("What gets papers rejected")
        if rejected and not rejected.startswith("Not available"):
            parts.append("What gets papers rejected here (past pattern, not a checklist; "
                         "raise a point only if this paper has the problem):\n" + rejected)
        for kind, variants, choice in (("Track", self.tracks, track), ("Paper type", self.types, paper_type)):
            if choice in variants:
                variant = variants[choice]
                parts.append(f"{kind}: {variant.name}" + (f"\n{variant.rules.strip()}" if variant.rules else ""))
        return "\n\n".join(parts)


def load_venue(path: Path) -> Venue:
    post = frontmatter.loads(path.read_text(encoding="utf-8"))
    return Venue(**{**post.metadata, "checked": str(post.metadata.get("checked", ""))}, body=post.content)


def all_venues(folder: Path = VENUES) -> dict[str, Venue]:
    found = [load_venue(p) for p in sorted(folder.glob("*/venue.md"))]
    return {v.id: v for v in found}
