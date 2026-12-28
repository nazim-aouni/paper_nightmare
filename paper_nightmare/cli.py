"""Command line interface."""

from __future__ import annotations

import sys
import threading
import webbrowser
from pathlib import Path
from typing import Annotated, Literal

import typer

from . import testset as tests
from .config import DATA, models
from .pipeline import Pipeline, new_run
from .providers import ProviderError, usable_models
from .report import markdown, verdict_line
from .store import Store
from .venues import all_venues

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Simulate a venue's peer review on your own draft.")
testset_app = typer.Typer(no_args_is_help=True, help="Compare simulated reviews with real decisions.")
app.add_typer(testset_app, name="testset")

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")


@app.command()
def serve(port: int = 8321, open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True) -> None:
    """Start the web interface on this computer."""
    import uvicorn

    from .server import create_app

    url = f"http://127.0.0.1:{port}"
    typer.echo(f"Paper Nightmare is running at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


@app.command("models")
def list_models() -> None:
    """Show the models and whether you can use them now."""
    usable = {m.id for m in usable_models()}
    for model in models().values():
        typer.echo(f"{'ready' if model.id in usable else '  -  '}  {model.id:55} {model.label}")


def _execute(store: Store, run: dict) -> dict:
    """Run in a thread so that Ctrl+C stops cleanly."""
    cancel = threading.Event()
    pipeline = Pipeline(store, run, all_venues()[run["venue"]], cancel)
    thread = threading.Thread(target=pipeline.execute)
    thread.start()
    shown = set()
    try:
        while thread.is_alive():
            thread.join(0.5)
            for step in list(run["steps"]):
                mark = (step["key"], step["status"])
                if step["status"] != "running" and mark not in shown:
                    shown.add(mark)
                    typer.echo(f"  {step['status']:7} {step['finished'] - step['started']:5.0f} s  {step['label']}"
                               + (f" ({step['detail']})" if step.get("detail") else ""))
    except KeyboardInterrupt:
        cancel.set()
        thread.join()
    return run


@app.command()
def review(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    venue: str = "iclr-2027",
    track: str = "main",
    paper_type: Annotated[str | None, typer.Option("--type")] = None,
    reviewer_models: Annotated[str, typer.Option("--models", help="One model per reviewer, separated by commas. 'auto' is allowed.")] = "",
    prechecks: Annotated[Literal["off", "warn", "strict"], typer.Option(help="Check the format. 'strict' stops at a problem.")] = "off",
    finder: Annotated[bool, typer.Option(help="Look for problems that the reviewers missed.")] = False,
    public: Annotated[bool, typer.Option(help="The paper is public, so free models that keep data are allowed.")] = False,
    until: Annotated[str | None, typer.Option(help="Ignore related work after this date (YYYY-MM-DD).")] = None,
    out: Annotated[Path | None, typer.Option(help="Write the report to this Markdown file.")] = None,
) -> None:
    """Review one paper."""
    venues = all_venues()
    if venue not in venues:
        raise typer.BadParameter(f"Choose one of: {', '.join(venues)}", param_hint="--venue")
    store = Store(DATA)
    try:
        run = new_run(store, file, file.name, venues[venue], track=track, paper_type=paper_type, until=until,
                      reviewers=[{"model": m.strip()} for m in reviewer_models.split(",") if m.strip()],
                      prechecks=prechecks, finder=finder, public=public)
    except ProviderError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{run['id']}  {file.name}  {venues[venue].name}")
    _finish(store, _execute(store, run), out)


@app.command("continue")
def resume(run_id: str, out: Path | None = None) -> None:
    """Continue a review that was stopped or paused. Finished steps are not paid twice."""
    store = Store(DATA)
    run = store.get_run(run_id)
    if not run:
        typer.echo("This review does not exist.", err=True)
        raise typer.Exit(1)
    _finish(store, _execute(store, run), out)


def _finish(store: Store, run: dict, out: Path | None) -> None:
    if run["status"] != "done":
        typer.echo(f"{run['status']}: {run['error']}\nContinue with: paper-nightmare continue {run['id']}", err=True)
        raise typer.Exit(1)
    typer.echo(f"Verdict (uncalibrated): {verdict_line(run['verdict'])}")
    if out:
        out.write_text(markdown(run, all_venues()[run["venue"]], store.calls(run["id"])), encoding="utf-8")
        typer.echo(f"Report: {out}")


@testset_app.command("fetch")
def testset_fetch() -> None:
    """Download the test papers (for your own research use only)."""
    tests.fetch(typer.echo)


@testset_app.command("run")
def testset_run(
    only: Annotated[str, typer.Option(help="Paper IDs, separated by commas")] = "",
    reviewer_models: Annotated[str, typer.Option("--models")] = "",
    public: Annotated[bool, typer.Option(help="Allow free models that keep data. The test papers are public.")] = False,
) -> None:
    """Review the test papers that have no finished review yet. Stops when a usage limit is reached."""
    store, data = Store(DATA), tests.manifest()
    venue = all_venues()[data["venue"]]
    wanted = {i.strip() for i in only.split(",") if i.strip()}
    for paper in data["papers"]:
        if wanted and paper["id"] not in wanted:
            continue
        runs = [r for r in store.list_runs() if r["sha256"] == paper["sha256"] and r["venue"] == venue.id]
        if not wanted and any(r["status"] == "done" for r in runs):
            continue
        typer.echo(f"{paper['id']}  {paper['title']}")
        run = next((r for r in runs if r["status"] in ("paused", "stopped", "failed")), None) or new_run(
            store, tests.paper_path(paper), f"{paper['id']}.pdf", venue, until=data["until"], public=public,
            reviewers=[{"model": m.strip()} for m in reviewer_models.split(",") if m.strip()])
        run = _execute(store, run)
        if run["status"] != "done":
            typer.echo(f"{run['status']}: {run['error']}", err=True)
            raise typer.Exit(1)
        typer.echo(f"  {verdict_line(run['verdict'])}; real decision: {paper['decision']}")


@testset_app.command("results")
def testset_results() -> None:
    """Compare the finished reviews with the real decisions."""
    data = tests.results(Store(DATA))
    for row in data["rows"]:
        guess = f"{row['label']:10} {row['chance']:.0%}  ratings {row['ai_ratings']}" if row["run"] else "not reviewed yet"
        typer.echo(f"{row['id']}  real {row['decision']} {row['ratings']}  simulated {guess}")
    if data["done"]:
        typer.echo(f"Same decision: {data['agree']} of {data['done']}. Ten papers are too few to measure accuracy.")


if __name__ == "__main__":
    app()
