"""Export a run as one Markdown report."""

from __future__ import annotations

from .config import models
from .venues import Venue

FIX_TITLES = {"text": "Fix the text", "new_work": "Needs new work", "accept": "Cannot be fixed: state it as a limit",
              "clearer": "Already in the paper: make it easier to find", "ignore": "Wrong: ignore, or be ready to answer"}


def verdict_line(v: dict) -> str:
    text = v["label"] + (f", leaning {v['lean']}" if v["lean"] else "")
    if v["chance"] is not None:
        text += f" (chance of acceptance {v['low']:.0%} to {v['high']:.0%})"
    return f"{text}, {v['confidence']} confidence"


def markdown(run: dict, venue: Venue, calls: list[dict]) -> str:
    out = [f"# {run['title']}", "",
           f"Simulated review for **{venue.name}**, {venue.tracks[run['track']].name.lower()}"
           + (f", {venue.types[run['paper_type']].name.lower()} paper" if run.get("paper_type") else "") + ".", ""]
    if "verdict" in run:
        out += [f"## Verdict: {verdict_line(run['verdict'])}", "", run["verdict"]["why"], "",
                "This verdict is **uncalibrated**: it has not been tuned on past decisions.", ""]
    if run["options"]["prechecks"] == "off":
        out += ["Format not checked.", ""]
    for check in run.get("prechecks", []):
        out.append(f"- {check['name']}: {check['status']}. {check['detail']}")
    out += [""] if run.get("prechecks") else []
    if run["warnings"]:
        out += ["**Notes**", ""] + [f"- {w}" for w in run["warnings"]] + [""]
    if run.get("aggregated"):
        out += ["## Aggregated review", "", "| Severity | Point | What to do | Raised by | Fact check |", "|---|---|---|---|---|"]
        out += [f"| {g['severity']} | **{_cell(g['title'])}** {_cell(g['problem'])} | {_cell(g['action'])} | "
                f"{', '.join(g['members'])} | {g['check'] or 'not checked'} |" for g in run["aggregated"]] + [""]
    if run.get("fixes"):
        out += ["## Fix list", ""]
        for key, title in FIX_TITLES.items():
            if run["fixes"].get(key):
                out += [f"### {title}", ""] + [f"- [{i['severity']}] {i['title']} → {i['action']} ({i['source']})"
                                               for i in run["fixes"][key]] + [""]
    if run.get("meta"):
        out += ["## Meta-review", "", *_meta(run["meta"])]
    for r in run.get("reviews", []):
        out += [f"## {r['name']}", "", (f"{r['profile']['background']}; {r['profile']['experience']}. "
                f"Model: {models()[r['model']].label}."), "",
                ", ".join(f"{venue.scores[k].label}: **{v}**" for k, v in r["scores"].items())
                + f", percentile: {r['percentile']}", "", f"**{venue.text_fields['paper_summary']}.** {r['paper_summary']}", "",
                f"**{venue.text_fields['critical_strengths']}**", "", *[f"- {s}" for s in r["critical_strengths"]], "",
                f"**{venue.text_fields['critical_weaknesses']}**", ""]
        for f in r["findings"]:
            quote = f' Quote: "{f["quote"]}"' + ("" if f["quote_found"] else " (not found in the paper)") if f["quote"] else ""
            out.append(f"- **{f['id']}** [{f['severity']}, {f.get('check') or 'not checked'}] {f['claim']} ({f['location']}).{quote}")
        out += ["", f"**{venue.text_fields['questions_for_authors']}**", "", *[f"- {q}" for q in r["questions_for_authors"]],
                "", f"**Reasoning.** {r['rationale']}", ""]
    if run.get("rebuttal"):
        b = run["rebuttal"]
        out += ["## After your rebuttal", "", f"Before: {verdict_line(b['before'])}", "", f"After: {verdict_line(b['after'])}", ""]
        for reply in b["replies"]:
            out += [f"### Reviewer {reply['number']}", "", reply["rationale"], ""]
        out += _meta(b["meta"])
    if run.get("related", {}).get("closest"):
        out += ["## Closest related work", ""] + [
            f"- [{p['title']}]({p['url']}) ({p['date'][:4]}), {p['overlap']} overlap. {p['shares']} {p['differs']}"
            for p in run["related"]["closest"]] + [""]
    if calls:
        total = sum(c["cost"] or 0 for c in calls)
        out += ["## Calls", "", f"{len(calls)} calls, ${total:.2f} at API prices.", ""]
    return "\n".join(out)


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _meta(meta: dict) -> list[str]:
    out = [meta["summary"], "", "**Strengths**", "", *[f"- {s}" for s in meta["strengths"]], "",
           "**Decisive weaknesses**", "", *[f"- {s}" for s in meta["decisive_weaknesses"]], ""]
    if meta["disagreements"].strip():
        out += [f"**Disagreements.** {meta['disagreements']}", ""]
    return out + [f"**What would change the picture.** {meta['what_would_change']}", ""]
