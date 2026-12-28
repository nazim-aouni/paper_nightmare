"""Paths, environment and the model registry."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import yaml

PACKAGE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("PN_HOME") or PACKAGE.parent)
VENUES = ROOT / "venues"
DATA = Path(os.environ.get("PN_DATA") or ROOT / "data")


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            value = value.strip().strip("\"'")
            if value:
                os.environ.setdefault(key.strip(), value)


_load_env(ROOT / ".env")


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    company: str
    strong: bool
    rank: int
    pdf: bool
    price: tuple[float, float]
    cost: str  # subscription, paid or free
    trains: bool = False
    monthly_limit: float | None = None
    base_url: str | None = None
    custom: bool = False

    @property
    def provider(self) -> str:
        return self.id.split(":", 1)[0]

    @property
    def name(self) -> str:
        return self.id.split(":", 1)[1]


@lru_cache
def _registry() -> dict:
    return yaml.safe_load((PACKAGE / "models.yaml").read_text(encoding="utf-8"))


@lru_cache
def models() -> dict[str, Model]:
    from .model_settings import custom_models, model_overrides

    entries = {m["id"]: Model(**{**m, "price": tuple(m["price"])}) for m in _registry()["models"]}
    for item in custom_models():
        entries[item["id"]] = Model(**{**item, "price": tuple(item["price"])})
    for model_id, settings in model_overrides().items():
        if model_id in entries:
            if "price" in settings:
                settings["price"] = tuple(settings["price"])
            entries[model_id] = replace(entries[model_id], **settings)
    return entries


def providers() -> dict[str, dict]:
    return _registry()["providers"]


def subscription_limit() -> float:
    return float(os.environ.get("PN_SUBSCRIPTION_LIMIT", "0.8"))
