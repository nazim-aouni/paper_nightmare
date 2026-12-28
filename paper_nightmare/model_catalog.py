"""Live provider model names and token prices from Models.dev."""

from __future__ import annotations

import math
import re
import threading
import time

import httpx

SOURCE = "Models.dev"
CATALOG_URL = "https://models.dev/api.json"
REFRESH_SECONDS = 6 * 60 * 60
PROVIDER_IDS = {"anthropic": "anthropic", "openai": "openai", "gemini": "google", "openrouter": "openrouter"}
_MODEL_ID = re.compile(r"^[A-Za-z0-9._/:+-]{1,180}$")
_LOCK = threading.Lock()
_catalog: dict | None = None
_fetched_at = 0.0


class CatalogUnavailable(RuntimeError):
    """The live catalog could not be reached and no cached copy is available."""


def _load() -> tuple[dict, float]:
    global _catalog, _fetched_at
    with _LOCK:
        if _catalog is not None and time.time() - _fetched_at < REFRESH_SECONDS:
            return _catalog, _fetched_at
        try:
            response = httpx.get(CATALOG_URL, timeout=12, headers={"Accept": "application/json"})
            response.raise_for_status()
            fresh = response.json()
            if not isinstance(fresh, dict):
                raise ValueError("catalog response is not an object")
        except (httpx.HTTPError, ValueError) as error:
            if _catalog is not None:
                return _catalog, _fetched_at
            raise CatalogUnavailable("The live model catalog could not be reached.") from error
        _catalog, _fetched_at = fresh, time.time()
        return _catalog, _fetched_at


def catalog_models(provider: str) -> tuple[list[dict], float]:
    """Return priced text models for one app provider, with a six-hour server cache."""
    source_id = PROVIDER_IDS.get(provider)
    if source_id is None:
        raise ValueError("This provider does not have a live model catalog.")
    catalog, fetched_at = _load()
    entry = catalog.get(source_id) or {}
    models = entry.get("models") or {}
    result = []
    for model_id, info in models.items():
        if not isinstance(model_id, str) or not _MODEL_ID.fullmatch(model_id) or not isinstance(info, dict):
            continue
        if info.get("status") == "deprecated":
            continue
        description = " ".join((model_id, str(info.get("name", "")), str(info.get("family", ""))))
        if re.search(r"embedding|moderation|rerank|transcrib|text.?to.?speech|\btts\b", description, re.IGNORECASE):
            continue
        modalities = info.get("modalities") or {}
        if "text" not in modalities.get("input", []) or modalities.get("output") != ["text"]:
            continue
        costs = info.get("cost") or {}
        input_price, output_price = costs.get("input"), costs.get("output")
        if not all(isinstance(price, (int, float)) and math.isfinite(price) and price >= 0
                   for price in (input_price, output_price)):
            continue
        canonical = info.get("canonical_model_id") or model_id
        company = (canonical.split("/", 1)[0].lstrip("~").replace("-", " ").title()
                   if provider == "openrouter" else entry.get("name", provider))
        result.append({"model_id": model_id, "label": str(info.get("name") or model_id)[:100],
                       "input_price": float(input_price), "output_price": float(output_price),
                       "pdf": "pdf" in modalities.get("input", []), "company": company,
                       "source": SOURCE, "updated": info.get("last_updated")})
    result.sort(key=lambda model: model["label"].casefold())
    return result, fetched_at
