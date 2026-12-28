"""Locally saved model additions, per-model limits and provider credentials."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .config import DATA

_PATH = DATA / "model_settings.json"
_LOCK = threading.RLock()


def _read() -> dict:
    if not _PATH.exists():
        return {"models": [], "keys": {}, "overrides": {}}
    try:
        data = json.loads(_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError("Local model settings could not be read. Check data/model_settings.json.") from error
    if not isinstance(data, dict):
        raise RuntimeError("Local model settings are not valid. Check data/model_settings.json.")
    data.setdefault("models", [])
    data.setdefault("keys", {})
    data.setdefault("overrides", {})
    return data


def custom_models() -> list[dict]:
    with _LOCK:
        return list(_read()["models"])


def model_overrides() -> dict:
    with _LOCK:
        return dict(_read()["overrides"])


def provider_key(name: str) -> str | None:
    with _LOCK:
        return _read()["keys"].get(name)


def save_model(model: dict, *, key_name: str | None = None, key: str = "") -> None:
    with _LOCK:
        data = _read()
        existing = {item["id"]: i for i, item in enumerate(data["models"])}
        if model.get("custom"):
            if model["id"] in existing:
                data["models"][existing[model["id"]]] = model
            else:
                data["models"].append(model)
        data["overrides"][model["id"]] = {
            "monthly_limit": model.get("monthly_limit"),
            "base_url": model.get("base_url"),
            "price": model.get("price"),
            "cost": model.get("cost"),
            "label": model.get("label"),
            "pdf": model.get("pdf"),
            "strong": model.get("strong"),
            "trains": model.get("trains"),
        }
        if key_name and key.strip():
            data["keys"][key_name] = key.strip()
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = _PATH.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(_PATH)
