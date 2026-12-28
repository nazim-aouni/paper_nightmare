"""Local web server: a small JSON API and the static interface."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__, testset
from .config import DATA, PACKAGE, models, providers, subscription_limit
from . import model_settings
from . import model_catalog
from .parsing import SUFFIXES
from .pipeline import Pipeline, new_run
from .providers import ProviderError, available, subscription_usage, usable_models
from .report import markdown
from .store import Store
from .venues import all_venues

MAX_UPLOAD = 50_000_000
STALE = 1800  # seconds without news before a run started elsewhere counts as interrupted


class ReviewerChoice(BaseModel):
    model: str = "auto"
    background: str = Field("", max_length=300)
    experience: str = Field("", max_length=300)
    focus: str = Field("", max_length=300)


class RunOptions(BaseModel):
    venue: str
    track: str = "main"
    paper_type: str | None = None
    reviewers: list[ReviewerChoice] = Field([], max_length=6)
    roles: dict[str, str] = {}
    prechecks: Literal["off", "warn", "strict"] = "off"
    finder: bool = False
    public: bool = False
    until: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class Rebuttal(BaseModel):
    answers: dict[int, str]


class ModelRegistration(BaseModel):
    provider: Literal["anthropic", "openai", "gemini", "openrouter", "ollama"]
    model_id: str = Field(min_length=1, max_length=180)
    label: str = Field(min_length=1, max_length=100)
    input_price: float = Field(0, ge=0, le=100_000)
    output_price: float = Field(0, ge=0, le=100_000)
    monthly_limit: float | None = Field(None, gt=0, le=1_000_000)
    api_key: str = Field("", max_length=8192)
    base_url: str = Field("", max_length=500)
    pdf: bool = False
    strong: bool = False
    trains: bool = True


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(title="Paper Nightmare", version=__version__, docs_url=None, redoc_url=None)
    # Only this computer may use the server, whatever name a web page uses to reach it.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    store = store or Store(DATA)
    pool = ThreadPoolExecutor(2)
    active: dict[str, threading.Event] = {}
    lock = threading.Lock()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Requests from other sites are not allowed."}, 403)
            if int(request.headers.get("content-length") or 0) > MAX_UPLOAD + 100_000:
                return JSONResponse({"detail": "This file is larger than 50 MB."}, 413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-cache"
        return response

    def find(run_id: str) -> dict:
        run = store.get_run(run_id) if re.fullmatch(r"\d{8}-[0-9a-f]{8}", run_id) else None
        if not run:
            raise HTTPException(404, "This review does not exist.")
        return settle(run)

    def settle(run: dict) -> dict:
        """A run that nobody is working on any more was interrupted, for example by a restart."""
        if run["status"] in ("queued", "running") and run["id"] not in active and (
                run["owner"] == "server" or time.time() - run.get("updated", 0) > STALE):
            run["status"], run["error"] = "stopped", "This review was interrupted. You can continue it."
        return run

    def venue_of(run: dict):
        venue = all_venues().get(run["venue"])
        if not venue:
            raise HTTPException(409, f"The venue file '{run['venue']}' is missing.")
        return venue

    def launch(run: dict, work) -> None:
        with lock:
            if run["id"] in active:
                raise HTTPException(409, "This review is already running.")
            active[run["id"]] = cancel = threading.Event()
            run["owner"], run["status"] = "server", "queued"
            store.save_run(run)

        def job():
            try:
                work(Pipeline(store, run, venue_of(run), cancel))
            finally:
                active.pop(run["id"], None)

        pool.submit(job)

    @app.exception_handler(ProviderError)
    async def provider_error(_request, error):
        return JSONResponse({"detail": str(error)}, 400)

    @app.get("/api/setup")
    def setup() -> dict:
        status = available()
        usable = {m.id for m in usable_models(status)}
        month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0,
                                                         microsecond=0).timestamp()
        spent = store.model_costs_since(month_start)

        def model_data(model) -> dict:
            used = round(spent.get(model.id, 0.0), 6)
            within_limit = model.monthly_limit is None or used < model.monthly_limit
            return {"id": model.id, "label": model.label, "company": model.company, "strong": model.strong,
                    "pdf": model.pdf,
                    "trains": model.trains, "cost": model.cost, "price": model.price, "provider": model.provider,
                    "usable": model.id in usable and within_limit, "custom": model.custom,
                    "monthly_limit": model.monthly_limit,
                    "spent": used, "remaining": round(max(0, model.monthly_limit - used), 6)
                    if model.monthly_limit is not None else None}

        return {
            "version": __version__,
            "venues": [v.model_dump(exclude={"body"}) | {"has_digest": not v.section("What gets papers rejected").startswith("Not available")}
                       for v in all_venues().values()],
            "models": [model_data(m) for m in models().values()],
            "providers": [{"id": k, **v, "ready": status.get(k, False)} for k, v in providers().items()],
            "usage": [{"window": k, "used": u, "resets": r} for k, (u, r) in subscription_usage().items()],
            "usage_limit": subscription_limit(),
        }

    @app.post("/api/models", status_code=201)
    def add_model(body: ModelRegistration) -> dict:
        model_name = body.model_id.strip()
        if not re.fullmatch(r"[A-Za-z0-9._/:+-]{1,180}", model_name):
            raise HTTPException(422, "Use letters, numbers, dots, slashes, colons, plus signs, underscores or hyphens for the model ID.")
        provider_info = providers().get(body.provider, {})
        key_name = provider_info.get("env")
        if key_name and not (body.api_key.strip() or os.environ.get(key_name) or model_settings.provider_key(key_name)):
            raise HTTPException(422, "Enter an API key for this provider, or configure one in .env first.")
        base_url = None
        if body.provider == "ollama":
            base_url = body.base_url.strip() or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
            parsed = urlparse(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise HTTPException(422, "Enter a complete Ollama URL, including http:// or https://.")
            base_url = base_url.rstrip("/")

        model_id = f"{body.provider}:{model_name}"
        current = models().get(model_id)
        custom = current is None or current.custom
        company = (model_name.split("/", 1)[0].lstrip("~").replace("-", " ").title()
                   if body.provider == "openrouter" else
                   {"anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google", "ollama": "Ollama"}.get(body.provider,
                                                                                                               body.provider))
        cost = "free" if body.input_price == body.output_price == 0 else "paid"
        entry = {"id": model_id, "monthly_limit": body.monthly_limit, "base_url": base_url,
                 "custom": custom, "label": body.label.strip(), "price": [body.input_price, body.output_price],
                 "cost": cost, "company": company, "pdf": body.pdf,
                 "strong": body.strong, "trains": body.trains}
        if custom:
            entry |= {"rank": 5 if body.strong else 99}
        try:
            model_settings.save_model(entry, key_name=key_name, key=body.api_key)
        except RuntimeError as error:
            raise HTTPException(500, str(error)) from error
        models.cache_clear()
        return {"id": model_id}

    @app.get("/api/model-catalog/{provider}")
    def list_model_catalog(provider: str) -> dict:
        if provider == "ollama":
            from .providers import installed_ollama_models

            configured = {model.name: model for model in models().values() if model.provider == "ollama"}
            entries = []
            for model_name in installed_ollama_models():
                existing = configured.get(model_name)
                entries.append({"model_id": model_name, "label": existing.label if existing else model_name,
                                "input_price": 0, "output_price": 0,
                                "pdf": existing.pdf if existing else False, "source": "Ollama local"})
            return {"models": entries, "source": "Ollama local"}
        if provider not in model_catalog.PROVIDER_IDS:
            raise HTTPException(404, "Unknown model provider.")
        try:
            entries, fetched_at = model_catalog.catalog_models(provider)
        except model_catalog.CatalogUnavailable as error:
            raise HTTPException(503, str(error)) from error
        return {"models": entries, "source": model_catalog.SOURCE, "fetched_at": fetched_at}

    @app.get("/api/runs")
    def list_runs() -> list[dict]:
        keep = ("id", "created", "status", "title", "venue_name", "verdict", "error")
        return [{k: r.get(k) for k in keep} for r in map(settle, store.list_runs())]

    @app.post("/api/runs", status_code=201)
    def create(file: UploadFile = File(), options: str = Form()) -> dict:  # noqa: B008
        try:
            chosen = RunOptions.model_validate(json.loads(options))
        except ValueError as error:
            raise HTTPException(422, "Some options are not valid.") from error
        venue = all_venues().get(chosen.venue)
        if not venue:
            raise HTTPException(422, "Unknown venue.")
        name = Path((file.filename or "paper").replace("\\", "/")).name[:150]
        suffix = Path(name).suffix.lower()
        if suffix not in SUFFIXES:
            raise HTTPException(422, "Use a PDF, a .tex file, a .zip with the LaTeX source, or a text file.")
        content = file.file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise HTTPException(413, "This file is larger than 50 MB.")
        if suffix == ".pdf" and b"%PDF-" not in content[:1024]:
            raise HTTPException(422, "This file is not a PDF.")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ("paper" + suffix)
            path.write_bytes(content)
            run = new_run(store, path, name, venue, track=chosen.track, paper_type=chosen.paper_type,
                          reviewers=[r.model_dump() for r in chosen.reviewers], roles=chosen.roles,
                          prechecks=chosen.prechecks, finder=chosen.finder, public=chosen.public,
                          until=chosen.until, owner="server")
        launch(run, Pipeline.execute)
        return {"id": run["id"]}

    @app.get("/api/runs/{run_id}")
    def read(run_id: str) -> dict:
        return find(run_id) | {"calls": store.calls(run_id)}

    @app.post("/api/runs/{run_id}/stop")
    def stop(run_id: str) -> dict:
        event = active.get(run_id)
        if event:
            event.set()
        return {"stopping": bool(event)}

    @app.post("/api/runs/{run_id}/continue")
    def resume(run_id: str) -> dict:
        run = find(run_id)
        if run["status"] not in ("stopped", "paused", "failed"):
            raise HTTPException(409, "This review cannot be continued now.")
        launch(run, Pipeline.execute)
        return {"id": run_id}

    @app.post("/api/runs/{run_id}/rebuttal")
    def rebuttal(run_id: str, body: Rebuttal) -> dict:
        run = find(run_id)
        if run["status"] != "done":
            raise HTTPException(409, "Wait until the review is finished.")
        answers = {n: a.strip() for n, a in body.answers.items() if a.strip()}
        if not answers or sum(map(len, answers.values())) > 100_000:
            raise HTTPException(422, "Write an answer to at least one reviewer (100,000 characters at most).")
        launch(run, lambda pipeline: pipeline.rebut(answers))
        return {"id": run_id}

    @app.delete("/api/runs/{run_id}")
    def delete(run_id: str) -> dict:
        run = find(run_id)
        if run_id in active or run["status"] in ("queued", "running"):
            raise HTTPException(409, "Stop this review before you delete it.")
        store.delete_run(run_id)
        shutil.rmtree(store.run_folder(run_id), ignore_errors=True)
        return {"deleted": run_id}

    @app.get("/api/runs/{run_id}/report.md")
    def report(run_id: str) -> PlainTextResponse:
        run = find(run_id)
        name = re.sub(r"[^A-Za-z0-9]+", "-", run["title"]).strip("-")[:60] or "paper"
        return PlainTextResponse(markdown(run, venue_of(run), store.calls(run_id)), media_type="text/markdown",
                                 headers={"Content-Disposition": f'attachment; filename="review-{name}.md"'})

    @app.get("/api/testset")
    def test_results() -> dict:
        return testset.results(store)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(PACKAGE / "web" / "index.html")

    app.mount("/static", StaticFiles(directory=PACKAGE / "web"), name="static")
    return app
