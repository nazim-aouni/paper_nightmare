"""The whole process with a fake model, then the same through the web server."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from paper_nightmare.config import models
from paper_nightmare.pipeline import Pipeline, new_run
from paper_nightmare.providers import ProviderError, UsageLimit
from paper_nightmare.report import markdown
from paper_nightmare.server import create_app


@pytest.mark.parametrize("venue_id", ["iclr-2027", "neurips-2026", "tmlr"])
def test_full_run(fake, store, paper, venues, venue_id):
    venue = venues[venue_id]
    run = new_run(store, paper, "draft.txt", venue, prechecks="warn", finder=True)
    Pipeline(store, run, venue).execute()
    assert run["status"] == "done", run["error"]
    assert len(run["reviews"]) == venue.reviewers
    points = [f for r in run["reviews"] for f in r["findings"]]
    assert sorted(m for g in run["aggregated"] for m in g["members"]) == sorted(f["id"] for f in points)
    assert all(f["quote_found"] and f["check"] and f["checked_by"] != f["raised_by"] for f in points + run["extra"])
    assert run["verdict"]["label"] in [*venue.decision.verdicts, "Borderline"]
    report = markdown(run, venue, store.calls(run["id"]))
    assert "uncalibrated" in report and "## Aggregated review" in report and "Page limit" in report


def test_reviewers_stay_blind_and_settings_are_used(fake, store, paper, venues):
    run = new_run(store, paper, "draft.txt", venues["iclr-2027"], reviewers=[
        {"model": "claude-code:claude-sonnet-5-6", "background": "theoretical mathematics", "experience": "convergence proofs"}])
    Pipeline(store, run, venues["iclr-2027"]).execute()
    first = run["reviews"][0]
    assert first["model"] == "claude-code:claude-sonnet-5-6" and first["profile"]["background"] == "theoretical mathematics"
    assert "prechecks" not in run and "Format not checked" in markdown(run, venues["iclr-2027"], [])
    prompts = [r.prompt for _, r in fake.requests if "independent, blind reviewers" in r.prompt]
    assert len(prompts) == 3 and not any("R1-W" in p or "9 pages" in p for p in prompts)
    meta = next(r.prompt for _, r in fake.requests if "Write the meta-review" in r.prompt)
    assert "Sonnet" not in meta and "Opus" not in meta


def test_strict_format_check_stops_before_any_call(fake, store, paper, venues):
    run = new_run(store, paper, "draft.txt", venues["neurips-2026"], prechecks="strict")
    Pipeline(store, run, venues["neurips-2026"]).execute()
    assert run["status"] == "failed" and "Paper checklist" in run["error"] and not fake.requests


def test_pause_and_continue_does_not_pay_twice(fake, store, paper, venues):
    venue = venues["iclr-2027"]
    run = new_run(store, paper, "draft.txt", venue)
    fake.fail["Merge the reviewers' criticisms"] = UsageLimit("Limit reached")
    Pipeline(store, run, venue).execute()
    assert run["status"] == "paused" and "Limit" in run["error"]
    before = len(fake.requests)
    fake.fail.clear()
    again = Pipeline(store, store.get_run(run["id"]), venue).execute()
    assert again["status"] == "done"
    assert len(fake.requests) == before + 2  # only the aggregator and the meta-review


def test_one_failed_review_does_not_stop_the_run(fake, store, paper, venues):
    run = new_run(store, paper, "draft.txt", venues["iclr-2027"], reviewers=[{}, {"background": "broken one"}])
    fake.fail["- Background: broken one"] = ProviderError("No answer")
    Pipeline(store, run, venues["iclr-2027"]).execute()
    assert run["status"] == "done" and [r["number"] for r in run["reviews"]] == [1, 3]
    assert any("A review is missing" in w for w in run["warnings"])


def test_aggregator_failure_keeps_every_point(fake, store, paper, venues):
    run = new_run(store, paper, "draft.txt", venues["iclr-2027"])
    fake.fail["Merge the reviewers' criticisms"] = ProviderError("Bad answer")
    Pipeline(store, run, venues["iclr-2027"]).execute()
    assert run["status"] == "done" and all(len(g["members"]) == 1 for g in run["aggregated"])


def test_private_papers_never_reach_models_that_keep_data(fake, store, paper, venues):
    with pytest.raises(ProviderError, match="public"):
        new_run(store, paper, "draft.txt", venues["iclr-2027"], reviewers=[{"model": "gemini:gemini-4-hydrogen"}])
    run = new_run(store, paper, "draft.txt", venues["iclr-2027"], finder=True)
    Pipeline(store, run, venues["iclr-2027"]).execute()
    assert not any(models()[m].trains for m, _ in fake.requests)


@pytest.fixture
def client(fake, store):
    with TestClient(create_app(store)) as client:
        yield client


def _wait(client, run_id):
    for _ in range(100):
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] not in ("queued", "running"):
            return run
        time.sleep(0.05)
    raise AssertionError("The run did not finish")


def _create(client, paper, **options):
    return client.post("/api/runs", files={"file": ("..\\..\\draft.txt", paper.read_bytes())},
                       data={"options": json.dumps({"venue": "iclr-2027", **options})})


def test_web_flow(client, paper):
    run_id = _create(client, paper, prechecks="warn").json()["id"]
    run = _wait(client, run_id)
    assert run["status"] == "done" and run["filename"] == "draft.txt" and run["calls"]
    assert client.get("/api/runs").json()[0]["id"] == run_id
    assert client.post(f"/api/runs/{run_id}/rebuttal", json={"answers": {"1": " "}}).status_code == 422
    assert client.post(f"/api/runs/{run_id}/rebuttal", json={"answers": {"1": "See Table 9."}}).status_code == 200
    run = _wait(client, run_id)
    assert run["rebuttal"]["replies"][0]["number"] == 1 and {"before", "after"} <= run["rebuttal"].keys()
    report = client.get(f"/api/runs/{run_id}/report.md")
    assert "After your rebuttal" in report.text and "attachment" in report.headers["content-disposition"]
    assert client.delete(f"/api/runs/{run_id}").status_code == 200
    assert client.get(f"/api/runs/{run_id}").status_code == 404


def test_web_refuses_bad_requests(client, paper, tmp_path):
    fake_pdf = client.post("/api/runs", files={"file": ("a.pdf", b"hello")}, data={"options": '{"venue": "iclr-2027"}'})
    assert fake_pdf.status_code == 422
    assert _create(client, paper, venue="unknown").status_code == 422
    assert _create(client, paper, reviewers=[{"model": "gemini:gemini-4-hydrogen"}]).status_code == 400
    assert client.post("/api/runs/20260101-00000000/stop", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/runs", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/runs/..%2f..%2fsecret").status_code == 404


def test_interrupted_run_can_continue(client, store, paper, venues):
    run = new_run(store, paper, "draft.txt", venues["iclr-2027"], owner="server")
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "stopped"
    assert client.post(f"/api/runs/{run['id']}/continue").status_code == 200
    assert _wait(client, run["id"])["status"] == "done"


def test_pages(client):
    page = client.get("/")
    assert "Paper Nightmare" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    assert {v["id"] for v in client.get("/api/setup").json()["venues"]} == {"iclr-2027", "neurips-2026", "tmlr"}
    assert len(client.get("/api/testset").json()["rows"]) == 10
