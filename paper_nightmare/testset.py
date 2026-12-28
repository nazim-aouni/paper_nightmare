"""The test set: papers with a known decision, and a comparison with the simulated reviews."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

from .config import ROOT
from .store import Store

FOLDER = ROOT / "testset"


def manifest() -> dict:
    path = FOLDER / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"venue": "", "papers": []}


def paper_path(paper: dict) -> Path:
    return FOLDER / "papers" / f"{paper['id']}.pdf"


def fetch(report=print) -> None:
    """Download the papers that are missing and check that they are the expected files."""
    data = manifest()
    (FOLDER / "papers").mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for paper in data["papers"]:
            path = paper_path(paper)
            if not path.exists():
                content = client.get(data["source"].format(first=paper["id"][0].lower(), id=paper["id"])).raise_for_status().content
                if hashlib.sha256(content).hexdigest() != paper["sha256"]:
                    raise ValueError(f"{paper['id']}: the downloaded file is not the expected one.")
                path.write_bytes(content)
            report(f"{paper['id']}  ready  {paper['title']}")


def results(store: Store) -> dict:
    """Pair each paper with its latest finished run."""
    data = manifest()
    runs = [r for r in store.list_runs() if r["venue"] == data["venue"] and "verdict" in r]
    rows = []
    for paper in data["papers"]:
        run = next((r for r in runs if r["sha256"] == paper["sha256"]), None)
        row = {k: paper[k] for k in ("id", "title", "decision", "ratings")} | {"run": None}
        if run:
            v = run["verdict"]
            predicted = "Accept" if "Accept" in (v["label"], v["lean"]) else "Reject"
            row |= {"run": run["id"], "label": v["label"], "lean": v["lean"], "chance": v["chance"],
                    "ai_ratings": v["scores"]["rating"], "percentiles": [r["percentile"] for r in run["reviews"]],
                    "agrees": predicted == paper["decision"]}
        rows.append(row)
    done = [r for r in rows if r["run"]]
    accepted = [r["chance"] for r in done if r["decision"] == "Accept"]
    rejected = [r["chance"] for r in done if r["decision"] == "Reject"]
    pairs = [(a > b) + 0.5 * (a == b) for a in accepted for b in rejected]
    return {"venue": data["venue"], "rows": rows, "done": len(done), "agree": sum(r["agrees"] for r in done),
            "ranking": sum(pairs) / len(pairs) if pairs else None}
