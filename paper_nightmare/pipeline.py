"""Runs the review process step by step. Every finished call is stored, so a stopped run can continue."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
import uuid
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import panel as panels
from . import prompts, related, verdict
from .config import models
from .parsing import QuoteFinder, read_draft
from .prechecks import run_prechecks
from .providers import Cancelled, Paper, ProviderError, Reply, Request, UsageLimit, complete, usable_models
from .store import Store
from .venues import Venue

FINDER_ROUNDS = 2
STEPS = ["read", "prechecks", "facts", "related", "reviews", "finder", "check", "aggregate", "meta", "verdict"]
LABELS = {"read": "Read the paper", "prechecks": "Check the format", "facts": "List the claims, choose the reviewers",
          "related": "Search related work", "reviews": "Write the reviews", "finder": "Look for missed problems",
          "check": "Check every criticism", "aggregate": "Merge the criticisms", "meta": "Write the meta-review",
          "verdict": "Work out the verdict"}
_MODEL_BUDGET_LOCK = threading.Lock()
_MODEL_BUDGET_LOCKS: dict[str, threading.Lock] = {}


def _model_budget_lock(model_id: str) -> threading.Lock:
    with _MODEL_BUDGET_LOCK:
        return _MODEL_BUDGET_LOCKS.setdefault(model_id, threading.Lock())


def _month_start() -> float:
    return dt.datetime.now(dt.timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def new_run(store: Store, file: Path, filename: str, venue: Venue, *, track: str = "main", paper_type: str | None = None,
            reviewers: list[dict] | None = None, roles: dict | None = None, prechecks: str = "off",
            finder: bool = False, public: bool = False, until: str | None = None, owner: str = "cli") -> dict:
    """Create a run. `reviewers` holds one dict per reviewer: model, background, experience, focus (all optional)."""
    if track not in venue.tracks:
        raise ProviderError(f"{venue.name} has no track '{track}'.")
    if venue.types and paper_type not in venue.types:
        paper_type = "general" if "general" in venue.types else next(iter(venue.types))
    wanted = list(reviewers or [])[: venue.reviewers]
    wanted += [{}] * (venue.reviewers - len(wanted))
    profiles = [{k: str(r.get(k) or "").strip() for k in ("background", "experience", "focus")} for r in wanted]
    content = file.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    spent = store.model_costs_since(_month_start())
    usable = [m for m in usable_models()
              if m.monthly_limit is None or spent.get(m.id, 0.0) < m.monthly_limit]
    panel = panels.assign([r.get("model") or panels.AUTO for r in wanted], roles or {}, usable, public,
                          int(digest[:6], 16))
    picked = [panel["fact_checker"]] if panel["fact_checker"] != panels.AUTO else []
    keeps = [models()[i].label for i in {*panel["reviewers"], panel["problem_finder"], panel["aggregator"],
                                         panel["meta_reviewer"], *picked} if models()[i].trains]
    if keeps and not public:
        raise ProviderError(f"{', '.join(keeps)} may keep or use what you send. Mark the paper as public, or choose "
                            "another model.")
    now = time.time()
    run = {
        "id": time.strftime("%Y%m%d-", time.localtime(now)) + uuid.uuid4().hex[:8], "created": now, "status": "queued",
        "filename": filename, "sha256": digest, "title": Path(filename).stem, "venue": venue.id,
        "venue_name": venue.name, "track": track, "paper_type": paper_type if venue.types else None,
        "options": {"prechecks": prechecks, "finder": finder, "public": public,
                    "until": until or dt.date.today().isoformat()},
        "owner": owner, "wanted_profiles": profiles, "panel": panel,
        "warnings": panels.warnings(panel, usable, public), "steps": [], "error": None,
    }
    folder = store.run_folder(run["id"])
    (folder / ("paper" + file.suffix.lower())).write_bytes(content)
    store.save_run(run)
    return run


class Pipeline:
    def __init__(self, store: Store, run: dict, venue: Venue, cancel: threading.Event | None = None):
        self.store, self.run, self.venue = store, run, venue
        self.cancel = cancel or threading.Event()
        self._lock = threading.RLock()
        self.usable = usable_models()
        self.rules = venue.rules_for(run["track"], run.get("paper_type"))
        self.file = next(store.run_folder(run["id"]).glob("paper.*"))
        self.paper: Paper | None = None

    # --- bookkeeping ---

    def _save(self, **changes) -> None:
        with self._lock:
            self.run.update(changes, updated=time.time())
            self.store.save_run(self.run)

    def _step(self, key: str, label: str | None = None):
        return _Step(self, key, label or LABELS[key])

    def _warn(self, text: str) -> None:
        with self._lock:
            if text not in self.run["warnings"]:
                self.run["warnings"].append(text)

    def _ask(self, step: str, model_id: str, prompt: tuple[str, dict], with_paper: bool = True) -> dict:
        text, schema = prompt
        paper = self.paper if with_paper else None
        key = hashlib.sha256(json.dumps([model_id, text, schema, with_paper, self.run["sha256"]]).encode()).hexdigest()
        cached = self.store.cached_call(self.run["id"], key)
        if cached:
            return json.loads(cached["response"])
        if self.cancel.is_set():
            raise Cancelled()
        model = models()[model_id]
        gate = _model_budget_lock(model_id) if model.monthly_limit is not None else nullcontext()
        with gate:
            if model.monthly_limit is not None:
                spent = self.store.model_costs_since(_month_start()).get(model_id, 0.0)
                if spent >= model.monthly_limit:
                    raise UsageLimit(f"{model.label} reached its monthly app spend limit of ${model.monthly_limit:.2f}.")
            reply: Reply = complete(model, Request(text, schema, paper, cancel=self.cancel))
            self.store.save_call(self.run["id"], step, key, model_id, text, reply)
        return reply.data

    # --- the process ---

    def execute(self) -> dict:
        self._save(status="running", error=None, steps=[s for s in self.run["steps"] if s["status"] == "done"])
        try:
            self._read()
            self._prechecks()
            self._facts()
            self._related()
            self._reviews()
            if self.run["options"]["finder"]:
                self._finder()
            self._check()
            self._aggregate()
            self._meta_and_verdict()
            self._save(status="done", finished=time.time())
        except Cancelled:
            self._save(status="stopped", error="You stopped this run. You can continue it at any time.")
        except UsageLimit as error:
            self._save(status="paused", error=str(error))
        except (ProviderError, ValueError) as error:
            self._save(status="failed", error=str(error))
        except Exception as error:  # keep the run readable whatever happens
            self._save(status="failed", error=f"Unexpected error: {type(error).__name__}: {error}")
            raise
        return self.run

    def _read(self) -> None:
        with self._step("read"):
            self.draft = read_draft(self.file)
            self.quotes = QuoteFinder(self.draft.text)
            pdf = self.file if self.file.suffix == ".pdf" else None
            if self.draft.hidden or self.draft.suspicious:
                pdf = None  # send only the text, where the reviewers are told to ignore instructions
                self._warn("The paper contains hidden text or text that looks like instructions to an AI reviewer. "
                           "Reviewers get the text only, not the PDF.")
            elif pdf and pdf.stat().st_size > 20_000_000:
                pdf = None
                self._warn("The PDF is larger than 20 MB, so reviewers read the text without the figures.")
            text = self.draft.text
            if len(text) > 600_000:
                text = text[:600_000]
                self._warn("The paper is very long. Only the first 600,000 characters are used.")
            self.paper = Paper(text, pdf)
            self._save(pages=len(self.draft.pages), hidden=self.draft.hidden, suspicious=self.draft.suspicious)

    def _prechecks(self) -> None:
        mode = self.run["options"]["prechecks"]
        if mode == "off":
            return
        if "prechecks" not in self.run:
            with self._step("prechecks"):
                self._save(prechecks=run_prechecks(self.draft, self.venue))
        failed = [f"{c['name']}: {c['detail']}" for c in self.run["prechecks"] if c["status"] == "warn"]
        if mode == "strict" and failed:
            raise ProviderError("The format check found a problem, and you asked to stop in that case. " + " ".join(failed))

    def _facts(self) -> None:
        if "facts" in self.run:
            return
        with self._step("facts"):
            wanted = self.run["wanted_profiles"]
            data = self._ask("facts", self.run["panel"]["preparer"], prompts.facts(len(wanted), wanted))
            profiles = [{k: given[k] or made[k] for k in given} for given, made in zip(wanted, data["reviewers"])]
            self._save(facts={k: data[k] for k in ("title", "field", "topic", "claims", "queries")},
                       profiles=profiles, title=data["title"] or self.run["title"])

    def _related(self) -> None:
        if "related" in self.run:
            return
        with self._step("related") as step:
            facts = self.run["facts"]
            found, answers = related.search(related.discreet(facts["queries"], facts["title"]), facts["title"], self.run["options"]["until"])
            silent = [name for name, count in answers.items() if count == 0]
            if silent:
                self._warn(f"No answer from {', '.join(silent)}, so the related-work search is less complete.")
            result = {"searched": len(found), "closest": [], "assessment": ""}
            if found:
                data = self._ask("related", self.run["panel"]["preparer"], prompts.novelty(facts, found), False)
                result["closest"] = [{**{k: found[c["number"] - 1][k] for k in ("title", "date", "url")},
                                      **{k: c[k] for k in ("shares", "differs", "overlap")}} for c in data["closest"]]
                result["assessment"] = data["assessment"]
            step["detail"] = f"{len(found)} papers found, {len(result['closest'])} close"
            self._save(related=result)

    def _reviews(self) -> None:
        shared = prompts.shared_facts(self.run["facts"], self.run["related"])
        reviews = {r["number"]: r for r in self.run.get("reviews", [])}

        def write(number: int) -> None:
            if number in reviews:
                return
            profile, model = self.run["profiles"][number - 1], self.run["panel"]["reviewers"][number - 1]
            with self._step(f"review-{number}", f"Reviewer {number}: {profile['background']}") as step:
                step["model"] = models()[model].label
                data = self._ask(f"review-{number}", model, prompts.review(self.venue, self.rules, profile, shared))
                findings = self._number(data.pop("critical_weaknesses"), f"R{number}-W", model)
                with self._lock:
                    reviews[number] = {"number": number, "name": f"Reviewer {number}", "model": model,
                                       "profile": profile, "findings": findings, **data}
                    self._save(reviews=[reviews[n] for n in sorted(reviews)])

        errors = self._parallel(write, range(1, len(self.run["profiles"]) + 1))
        if not reviews:
            raise errors[0]
        for error in errors:
            if isinstance(error, (UsageLimit, Cancelled)):
                raise error
            self._warn(f"A review is missing: {error}")

    def _number(self, findings: list[dict], prefix: str, model: str) -> list[dict]:
        return [{"id": f"{prefix}{i}", "raised_by": model, **f,
                 "quote_found": self.quotes.has(f["quote"]) if f["quote"].strip() else None}
                for i, f in enumerate(findings, 1)]

    def _parallel(self, work, items) -> list[Exception]:
        errors = []

        def guarded(item):
            try:
                work(item)
            except (ProviderError, Cancelled) as error:
                errors.append(error)

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(guarded, items))
        return errors

    def _all_findings(self) -> list[dict]:
        return [f for r in self.run["reviews"] for f in r["findings"]] + self.run.get("extra", [])

    def _finder(self) -> None:
        if "extra" in self.run:
            return
        with self._step("finder") as step:
            model, extra = self.run["panel"]["problem_finder"], []
            for _ in range(FINDER_ROUNDS):
                taken = [f for r in self.run["reviews"] for f in r["findings"]] + extra
                more = self._ask("finder", model, prompts.find_more(self.rules, taken))["critical_weaknesses"]
                if not more:
                    break
                extra = self._number([{k: f[k] for k in prompts.FINDING["properties"]} for f in extra + more], "P", model)
            step["detail"] = f"{len(extra)} more point(s)"
            self._save(extra=extra)

    def _check(self) -> None:
        todo = [f for f in self._all_findings() if "check" not in f]
        if not todo:
            return
        public = self.run["options"]["public"]
        groups: dict[str, list[dict]] = {}
        for finding in todo:
            checker = panels.checker_for(finding["raised_by"], self.run["panel"], self.usable, public)
            groups.setdefault(checker, []).append(finding)
        with self._step("check") as step:
            step["model"] = ", ".join(models()[m].label for m in groups)

            def check(item) -> None:
                model, findings = item
                answers = self._ask("check", model, prompts.fact_check(findings))["checks"]
                by_id = {a["id"]: a for a in answers}
                with self._lock:
                    for f in findings:
                        answer = by_id.get(f["id"])
                        f["check"] = answer["label"] if answer else "unsure"
                        f["check_reason"] = answer["reason"] if answer else "The fact checker skipped this point."
                        evidence = answer["evidence"].strip() if answer else ""
                        f["check_evidence"] = evidence
                        f["evidence_found"] = self.quotes.has(evidence) if evidence else None
                        f["checked_by"] = model
                    self._save()

            errors = self._parallel(check, groups.items())
            for error in errors:
                if isinstance(error, (UsageLimit, Cancelled)):
                    raise error
                self._warn(f"Some points were not checked: {error}")
            wrong = sum(f.get("check") in ("false", "addressed") for f in self._all_findings())
            step["detail"] = f"{len(todo)} checked, {wrong} wrong or already addressed"

    def _aggregate(self) -> None:
        if "aggregated" in self.run:
            return
        findings = [f for r in self.run["reviews"] for f in r["findings"]]
        with self._step("aggregate") as step:
            groups = []
            if findings:
                try:
                    values = self.venue.section("What this venue values")
                    groups = self._ask("aggregate", self.run["panel"]["aggregator"],
                                       prompts.aggregate(self.venue, values, findings), False)["groups"]
                except ProviderError as error:
                    if isinstance(error, UsageLimit):
                        raise
                    self._warn(f"The criticisms could not be merged, so each one is listed alone: {error}")
            merged = build_groups(groups, findings)
            step["detail"] = f"{len(findings)} points merged into {len(merged)}"
            self._save(aggregated=merged, fixes=fix_list(merged, self.run.get("extra", [])))

    def _meta_and_verdict(self) -> None:
        if "meta" not in self.run:
            with self._step("meta"):
                self._save(meta=self._ask("meta", self.run["panel"]["meta_reviewer"],
                                          prompts.meta_review(self.venue, self.rules, self.run["reviews"]), False))
        if "verdict" not in self.run:
            with self._step("verdict"):
                self._save(verdict=verdict.compute(self.venue, self.run["reviews"]))

    # --- rebuttal ---

    def rebut(self, answers: dict[int, str]) -> dict:
        """The user answers one or more reviewers. Scores move only when a reviewer names new evidence."""
        self._save(status="running", error=None)
        try:
            self._read()
            before = self.run["verdict"]
            updated = {}

            def respond(review: dict) -> None:
                answer = answers.get(review["number"], "").strip()
                if not answer:
                    return
                number = review["number"]
                with self._step(f"rebuttal-{number}", f"Reviewer {number} reads your answer"):
                    data = self._ask(f"rebuttal-{number}", review["model"],
                                     prompts.respond_to_rebuttal(self.venue, self.rules, review, answer))
                    updated[number] = apply_rebuttal(review, data) | {"answer": answer}

            errors = self._parallel(respond, self.run["reviews"])
            if errors:
                raise errors[0]
            after = [{**r, "scores": updated[r["number"]]["scores"], "percentile": updated[r["number"]]["percentile"]}
                     if r["number"] in updated else r for r in self.run["reviews"]]
            text = "\n\n".join(f"To Reviewer {n}: {u['answer']}\nReviewer {n} replies: {u['rationale']}"
                               for n, u in sorted(updated.items()))
            with self._step("meta-after", "Update the meta-review"):
                meta = self._ask("meta-after", self.run["panel"]["meta_reviewer"],
                                 prompts.meta_review(self.venue, self.rules, after, text), False)
            self._save(status="done", rebuttal={
                "replies": [{"number": n, **u} for n, u in sorted(updated.items())], "meta": meta,
                "before": before, "after": verdict.compute(self.venue, after)})
        except Cancelled:
            self._save(status="done", error="You stopped the rebuttal.")
        except (ProviderError, ValueError) as error:
            self._save(status="done", error=f"The rebuttal did not finish: {error}")
        return self.run


class _Step:
    """Context manager that records the state of one step for the interface."""

    def __init__(self, pipeline: Pipeline, key: str, label: str):
        self.pipeline = pipeline
        self.info = {"key": key, "label": label, "status": "running", "started": time.time()}

    def __enter__(self) -> dict:
        with self.pipeline._lock:
            steps = self.pipeline.run["steps"]
            steps[:] = [s for s in steps if s["key"] != self.info["key"]] + [self.info]
            self.pipeline._save()
        return self.info

    def __exit__(self, kind, error, _trace) -> None:
        self.info["finished"] = time.time()
        self.info["status"] = "done" if error is None else "stopped" if isinstance(error, (Cancelled, UsageLimit)) else "failed"
        if error is not None:
            self.info["detail"] = str(error) or "Stopped"
        self.pipeline._save()


def build_groups(groups: list[dict], findings: list[dict]) -> list[dict]:
    """Make sure that every point appears exactly once, then sort by severity. Wrong points go last."""
    by_id = {f["id"]: f for f in findings}
    seen, result = set(), []
    for group in groups:
        members = [m for m in dict.fromkeys(group["members"]) if m in by_id and m not in seen]
        if members:
            seen.update(members)
            result.append({**group, "members": members})
    for f in findings:
        if f["id"] not in seen:
            result.append({"members": [f["id"]], "title": f["claim"].split(". ")[0][:90], "problem": f["claim"],
                           "action": f["suggestion"], "severity": f["severity"], "disagreement": ""})
    for group in result:
        labels = {by_id[m].get("check") for m in group["members"]}
        group["check"] = next((x for x in ("true", "unsure", None, "addressed", "false") if x in labels), "unsure")
        group["fix"] = next((x for x in ("new_work", "text", "none")
                             if x in {by_id[m]["fix"] for m in group["members"]}), "none")
        group["reviewers"] = sorted({m.split("-")[0] for m in group["members"]})
    dismissed = ("addressed", "false")
    return sorted(result, key=lambda g: (g["check"] in dismissed, prompts.SEVERITY.index(g["severity"]),
                                         -len(g["reviewers"])))


def fix_list(groups: list[dict], extra: list[dict]) -> dict[str, list[dict]]:
    """Sort everything by what the author has to do."""
    items = [{"title": g["title"], "action": g["action"], "severity": g["severity"], "check": g["check"],
              "fix": g["fix"], "source": ", ".join(g["members"])} for g in groups]
    items += [{"title": f["claim"], "action": f["suggestion"], "severity": f["severity"], "check": f.get("check"),
               "fix": f["fix"], "source": f["id"]} for f in extra]
    items.sort(key=lambda i: prompts.SEVERITY.index(i["severity"]))
    ignore = [i for i in items if i["check"] == "false"]
    rest = [i for i in items if i["check"] != "false"]
    clearer = [i for i in rest if i["check"] == "addressed"]
    rest = [i for i in rest if i["check"] != "addressed"]
    return {"text": [i for i in rest if i["fix"] == "text"], "new_work": [i for i in rest if i["fix"] == "new_work"],
            "accept": [i for i in rest if i["fix"] == "none"], "clearer": clearer, "ignore": ignore}


def apply_rebuttal(review: dict, data: dict) -> dict:
    """A score changes only if the reviewer names new evidence."""
    if not data["new_evidence"].strip():
        return {**data, "scores": review["scores"], "percentile": review["percentile"], "changed": False}
    changed = data["scores"] != review["scores"] or data["percentile"] != review["percentile"]
    return {**data, "changed": changed}
