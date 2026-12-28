"""Decide which model plays which role."""

from __future__ import annotations

from .config import Model, models
from .providers import ProviderError

AUTO = "auto"


def _candidates(usable: list[Model], public: bool) -> list[Model]:
    """Strong models, best first. Free tiers that keep the data are used only for public papers."""
    order = {"subscription": 0, "paid": 1, "free": 2}
    good = [m for m in usable if m.strong and (public or not m.trains)]
    return sorted(good, key=lambda m: (m.rank, order[m.cost]))


def _resolve(choice: str, usable: list[Model]) -> Model:
    model = models().get(choice)
    if model is None:
        raise ProviderError(f"Unknown model: {choice}")
    if model not in usable:
        raise ProviderError(f"{model.label} is not available. Check its key or sign-in under Models.")
    return model


def assign(choices: list[str], roles: dict[str, str], usable: list[Model], public: bool, turn: int = 0) -> dict:
    """Return {'reviewers': [ids], 'problem_finder', 'aggregator', 'meta_reviewer', 'preparer', 'fact_checker'}.

    Automatic reviewers get one strong model per company, then the best model again. `turn` rotates them
    between papers, so that a profile is not tied to a model. The fact checker is chosen for each reviewer
    model when it is on auto.
    """
    ranked = _candidates(usable, public)
    fixed = [None if c == AUTO else _resolve(c, usable) for c in choices]
    if not ranked and (None in fixed or AUTO in [roles.get(r, AUTO) for r in ("aggregator", "meta_reviewer")]):
        raise ProviderError("No strong model is available for the automatic choice. Add a key or sign in under Models"
                            + ("." if public else ", or mark the paper as public to allow the free tiers."))
    taken = {m.company for m in fixed if m}
    pool = []
    for model in ranked:
        if model.company not in taken:
            taken.add(model.company)
            pool.append(model)
    empty = fixed.count(None)
    pool = (pool + [ranked[0]] * empty)[:empty] if ranked else []
    if pool:
        turn %= len(pool)
        pool = pool[turn:] + pool[:turn]
    reviewers = [(m or pool.pop(0)).id for m in fixed]
    best = ranked[0].id if ranked else reviewers[0]
    # Prefer a model that already reads the paper: its cached copy makes the other calls cheaper.
    result = {"reviewers": reviewers, "preparer": best}
    for role in ("problem_finder", "aggregator", "meta_reviewer"):
        choice = roles.get(role, AUTO)
        result[role] = best if choice == AUTO else _resolve(choice, usable).id
    choice = roles.get("fact_checker", AUTO)
    result["fact_checker"] = AUTO if choice == AUTO else _resolve(choice, usable).id
    return result


def checker_for(author: str, panel: dict, usable: list[Model], public: bool) -> str:
    """Who checks the points raised by `author`: another company if possible, then another model."""
    if panel["fact_checker"] != AUTO:
        return panel["fact_checker"]
    ranked = _candidates(usable, public)
    company = models()[author].company
    others = [m for m in ranked if m.company != company] or [m for m in ranked if m.name != models()[author].name]
    return others[0].id if others else author


def warnings(panel: dict, usable: list[Model], public: bool) -> list[str]:
    chosen = [models()[i] for i in panel["reviewers"]]
    notes = []
    if len({m.name for m in chosen}) < len(chosen):
        notes.append("Some reviewers use the same model, so they will probably agree more than humans would.")
    elif len({m.company for m in chosen}) < len(chosen):
        notes.append("Some reviewers come from the same company, so they may share blind spots.")
    weak = [m.label for m in chosen if not m.strong]
    if weak:
        notes.append(f"{', '.join(sorted(set(weak)))} is a small model. Its review will be weak.")
    checkers = [models()[checker_for(m.id, panel, usable, public)] for m in chosen]
    if any(c.company == m.company for c, m in zip(checkers, chosen)):
        notes.append("Some points are checked by a model from the company that raised them. A second provider would help.")
    return notes
