"""Optional checks of the format. Code only, no model."""

from __future__ import annotations

import re

from .parsing import Draft
from .venues import Venue


def run_prechecks(draft: Draft, venue: Venue) -> list[dict]:
    """Return a list of {name, status, detail}. Status is ok, warn or unknown."""
    rules, checks = venue.format, []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    if rules.max_pages is None:
        add("Page limit", "ok", f"{venue.name} has no strict page limit.")
    elif not draft.pages:
        add("Page limit", "unknown", "Upload the PDF to count pages.")
    else:
        main = _main_pages(draft.pages, rules.uncounted_sections)
        if main is None:
            add("Page limit", "unknown", "The references section was not found, so the main text cannot be counted.")
        elif main > rules.max_pages:
            add("Page limit", "warn", f"The main text seems to end on page {main}. The limit is {rules.max_pages}.")
        else:
            add("Page limit", "ok", f"The main text ends on page {main}. The limit is {rules.max_pages}.")

    if rules.anonymous:
        problems = _identity_clues(draft)
        add("Anonymity", "warn" if problems else "ok", " ".join(problems) or "No obvious clue about the authors.")

    for section, pattern in rules.required_sections.items():
        there = re.search(pattern, draft.text, re.IGNORECASE)
        add(section, "ok" if there else "warn", "Found." if there else f"No section called '{section}' was found.")

    missing = [m for m in re.findall(r"(?:Figure|Table|Section|Appendix|Eq\w*\.?)\s*\?\?", draft.text)]
    add("Broken references", "warn" if missing else "ok",
        f"{len(missing)} reference(s) show '??'." if missing else "No '??' in the text.")
    return checks


def _main_pages(pages: list[str], uncounted: str) -> int | None:
    """The page where the main text ends: at the references, or at a section that does not count."""
    headings = r"R\s?EFERENCES|References|Bibliography" + (f"|(?i:{uncounted})[.:]?" if uncounted else "")
    for number, page in enumerate(pages, 1):
        match = re.search(rf"^\s*(({headings})\s*$|(?i:{uncounted or '(?!)'})[.:]\s)", page, re.MULTILINE)
        if match:
            before = page[: match.start()]
            words = len(re.findall(r"[A-Za-z]{2,}", before))
            return number if words > 40 else number - 1
    return None


def _identity_clues(draft: Draft) -> list[str]:
    clues = []
    first = "\n".join(draft.pages[:1]) or draft.text[:4000]
    emails = [e for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", first) if "anonymous" not in e.lower()]
    if emails:
        clues.append(f"Email address on the first page: {emails[0]}.")
    if re.search(r"^\s*acknowledge?ments?\b", draft.text, re.IGNORECASE | re.MULTILINE):
        clues.append("There is an acknowledgments section.")
    links = [u for u in re.findall(r"github\.com/[\w.-]+/[\w.-]+", draft.text) if "anonym" in u.lower() or
             re.search(rf"(our|the|release|available|code)[^.\n]{{0,80}}{re.escape(u)}", draft.text, re.IGNORECASE)]
    links = [u for u in links if "anonym" not in u.lower()]
    if links:
        clues.append(f"A link may reveal the authors: {links[0]}.")
    author = str(draft.producer.get("Author", "")).strip()
    if author and "anonym" not in author.lower():
        clues.append("The PDF properties contain an author name.")
    return clues
