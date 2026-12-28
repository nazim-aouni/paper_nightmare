"""Prompts and JSON schemas for every role."""

from __future__ import annotations

import json

from .venues import Venue

SEVERITY = ["fatal", "major", "minor", "presentation"]
TEXT = {"type": "string"}
TEXTS = {"type": "array", "items": TEXT}


def _object(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


FINDING = _object(
    claim={"type": "string", "description": "One criticism only, in one to three sentences, specific to this paper"},
    location={"type": "string", "description": "Section, table, figure or equation"},
    quote={"type": "string", "description": "Exact words copied from the paper that show the problem, at most 40 "
                                            "words. Empty if the problem is something missing"},
    severity={"type": "string", "enum": SEVERITY},
    fix={"type": "string", "enum": ["text", "new_work", "none"],
         "description": "text: rewriting is enough. new_work: needs new experiments, proofs or data. none: cannot be fixed"},
    suggestion={"type": "string", "description": "The smallest change that would answer this point"},
)

SEVERITY_GUIDE = """Severity levels:
- fatal: the main claim fails if this is true
- major: could change the decision on its own. Most reviews have at most three
- minor: should be fixed, but would not change the decision
- presentation: wording, figures, structure"""


def facts(count: int, fixed: list[dict]) -> tuple[str, dict]:
    given = [f"Reviewer {i}: {json.dumps(p)}" for i, p in enumerate(fixed, 1) if any(p.values())]
    prompt = f"""Read the paper and prepare the facts that its reviewers will share. Do not judge the paper.

1. title, field (broad) and topic (narrow).
2. claims: the 3 to 6 main claims the paper makes about its own contribution, each in one sentence, with where it is made.
3. queries: 5 short keyword searches (3 to 7 words each) that would find the closest prior work. Use general technical terms. Never use the paper's title, the name of its method, or a sentence from it.
4. reviewers: exactly {count} different reviewer profiles suited to this paper. Together they must cover the method or theory, the evidence, and the paper's application or closest prior work. Each profile describes a background and an experience, never a mood or a level of strictness.
   Example: background "theoretical mathematics (probability, optimization)", experience "expert in convergence proofs", focus "assumptions, proofs, gap between theory and experiments"."""
    if given:
        prompt += ("\n   The user already chose the parts below. Copy each given value exactly, fill in only what is "
                   "empty, and make the other reviewers complement them.\n   " + "\n   ".join(given))
    schema = _object(
        title=TEXT, field=TEXT, topic=TEXT,
        claims={"type": "array", "minItems": 1, "items": _object(text=TEXT, location=TEXT)},
        queries={"type": "array", "minItems": 3, "maxItems": 6, "items": TEXT},
        reviewers={"type": "array", "minItems": count, "maxItems": count,
                   "items": _object(background=TEXT, experience=TEXT, focus=TEXT)},
    )
    return prompt, schema


def novelty(facts_: dict, papers: list[dict]) -> tuple[str, dict]:
    claims = "\n".join(f"C{i}. {c['text']}" for i, c in enumerate(facts_["claims"], 1))
    listing = "\n\n".join(f"[{i}] {p['title']} ({p['date'][:4]})\n{p['abstract']}" for i, p in enumerate(papers, 1))
    prompt = f"""A paper about "{facts_['topic']}" makes these claims:
{claims}

A keyword search found the papers below. Pick those that really matter for judging novelty, at most 8, closest first. For each one say what it shares with the claims and what is still different. You only see abstracts, so be careful: say "seems" when you cannot be sure. If none is close, return an empty list. The author sees your words but not the numbers above: describe claims in words and name papers by title.
overlap is high (does the same thing), medium (close idea or setting) or low (useful background).

<search_results>
{listing}
</search_results>"""
    schema = _object(
        closest={"type": "array", "maxItems": 8, "items": _object(
            number={"type": "integer", "minimum": 1, "maximum": len(papers)}, shares=TEXT, differs=TEXT,
            overlap={"type": "string", "enum": ["high", "medium", "low"]})},
        assessment={"type": "string", "description": "Two or three sentences for the author on how new the claims look. "},
    )
    return prompt, schema


def shared_facts(facts_: dict, related: dict) -> str:
    claims = "\n".join(f"C{i}. {c['text']} ({c['location']})" for i, c in enumerate(facts_["claims"], 1))
    close = "\n".join(f"- {p['title']} ({p['date'][:4]}). Shares: {p['shares']} Differs: {p['differs']}"
                      for p in related.get("closest", []))
    return (f"Main claims of the paper:\n{claims}\n\nClosest work found by a keyword search (abstracts only, may be "
            f"incomplete or wrong; use your own knowledge too):\n{close or '- nothing close was found'}")


def review(venue: Venue, rules: str, profile: dict, shared: str) -> tuple[str, dict]:
    fields = venue.text_fields
    percentile = {"type": "integer", "minimum": 0, "maximum": 100,
                  "description": f"Out of 100 typical submissions to {venue.name}, how many are weaker than this paper?"}
    schema = _object(
        paper_summary={"type": "string", "description": fields["paper_summary"]},
        critical_strengths={**TEXTS, "description": fields["critical_strengths"]},
        critical_weaknesses={"type": "array", "maxItems": 10, "items": FINDING,
                             "description": fields["critical_weaknesses"]},
        questions_for_authors={**TEXTS, "description": fields["questions_for_authors"]},
        scores=_object(**{k: {**s.schema(), "description": s.label} for k, s in venue.scores.items()}),
        percentile=percentile,
        rationale={"type": "string", "description": "Two to four sentences: the one or two reasons that decided your scores"},
    )
    rate = venue.decision.accept_rate
    base = f" About {rate:.0%} of the reviewed submissions are accepted." if rate else ""
    prompt = f"""You are one of the independent, blind reviewers of this paper. You do not see the other reviews.

{rules}

Your profile:
- Background: {profile['background']}
- Experience: {profile['experience']}
- You look hardest at: {profile['focus']}
Your profile is an emphasis, not a limit: read the whole paper and fill in the whole form.

{shared}

How to work:
- Judge by this venue's values above, not by general habit.
- First write the summary, the strengths and the weaknesses. Only then give the scores, consistent with what you wrote.
- Raise only points that matter for the decision or that clearly improve the paper. A few strong points are better than many weak ones. Fewer than four is fine.
- Each weakness is one criticism, tied to a place in the paper, with an exact quote when there is one. Check the appendix before you say that something is missing.
- If you doubt the novelty, name the prior work.
- Leave out page limits, templates and anonymity: they are checked separately. A notice that the venue printed on the page is not part of the paper.
- Use the whole range of the scales. Most submissions are not accepted, but a good paper deserves a good score.{base}
- percentile: out of 100 typical submissions to this venue, how many are weaker than this paper? Be precise, avoid round numbers.

{SEVERITY_GUIDE}"""
    return prompt, schema


def _points(findings: list[dict]) -> str:
    return "\n".join(f"{f['id']} [{f['severity']}] {f['claim']}" + (f" (about: {f['location']})" if f["location"] else "")
                     for f in findings)


def find_more(rules: str, taken: list[dict]) -> tuple[str, dict]:
    prompt = f"""Reviewers have already raised the points below about this paper. Find serious problems that are NOT on the list, by checking what reviewers often skip: consistency between text, tables and figures; whether each main claim has direct evidence; hidden assumptions; unfair or missing comparisons; statistics; steps of proofs; and what happens outside the tested setting.

Do not repeat or rephrase a point. Return only problems you can show in the paper. An empty list is a good answer if nothing serious is left.

{rules}

Points already taken:
{_points(taken)}

{SEVERITY_GUIDE}"""
    return prompt, _object(critical_weaknesses={"type": "array", "maxItems": 5, "items": FINDING})


def fact_check(findings: list[dict]) -> tuple[str, dict]:
    listing = "\n\n".join(f"{f['id']}: {f['claim']}\nWhere: {f['location']}\nQuote given: {f['quote'] or '(none)'}"
                          for f in findings)
    prompt = f"""Check each criticism below against the paper. You did not write them. Try to prove each one wrong before you accept it: look in the main text, the tables, the figures and the appendix.

Labels:
- true: the paper really has this problem
- false: the criticism misreads the paper or states something incorrect
- addressed: the paper already answers it somewhere
- unsure: the paper alone cannot settle it (for example a claim about other work)

Give an exact quote from the paper as evidence when there is one, and one or two sentences of reasoning. Do not soften the labels to be polite. Return every ID once.

<criticisms>
{listing}
</criticisms>"""
    schema = _object(checks={"type": "array", "minItems": len(findings), "items": _object(
        id={"type": "string", "enum": [f["id"] for f in findings]}, reason=TEXT, evidence=TEXT,
        label={"type": "string", "enum": ["true", "false", "addressed", "unsure"]})})
    return prompt, schema


def aggregate(venue: Venue, values: str, findings: list[dict]) -> tuple[str, dict]:
    listing = "\n\n".join(
        f"{f['id']} | severity given: {f['severity']} | fact check: {f.get('check') or 'not checked'}\n{f['claim']}"
        f"\nSuggestion: {f['suggestion']}" for f in findings)
    prompt = f"""Merge the reviewers' criticisms of one paper into a single list for an author who has little time.

Rules:
1. Merge two criticisms only if the same change to the paper would answer both. "No baseline X" and "no error bars" both concern experiments, but stay separate.
2. Put every ID in exactly one group. A criticism that nobody else raised is a group of one.
3. Set the severity of each group from the evidence and from what {venue.name} values, not from the number of reviewers. AI reviewers often share the same blind spots.
4. If reviewers disagree with each other about a point, say so in disagreement. Otherwise leave it empty.
5. title: at most 12 words. problem: one to three plain sentences. action: the smallest change that answers it.

What {venue.name} values:
{values}

{SEVERITY_GUIDE}

<criticisms>
{listing}
</criticisms>"""
    schema = _object(groups={"type": "array", "minItems": 1, "items": _object(
        members={"type": "array", "minItems": 1, "items": {"type": "string", "enum": [f["id"] for f in findings]}},
        title=TEXT, problem=TEXT, action=TEXT, severity={"type": "string", "enum": SEVERITY}, disagreement=TEXT)})
    return prompt, schema


def meta_review(venue: Venue, rules: str, reviews: list[dict], rebuttal: str = "") -> tuple[str, dict]:
    parts = []
    for r in reviews:
        points = "\n".join(f"- {f['id']} [{f['severity']}, fact check: {f.get('check') or 'not checked'}] {f['claim']}"
                           for f in r["findings"])
        scores = ", ".join(f"{venue.scores[k].label}: {v}" for k, v in r["scores"].items())
        parts.append(f"{r['name']} ({r['profile']['background']})\nScores: {scores}\nStrengths: "
                     f"{' '.join(r['critical_strengths'])}\nWeaknesses:\n{points}\nReasoning: {r['rationale']}")
    prompt = f"""You are the {venue.decider} for this paper. Write the meta-review that explains how the reviews should be weighed.

{rules}

<reviews>
{chr(10).join(parts)}
</reviews>
{f'<author_response>{chr(10)}{rebuttal}{chr(10)}</author_response>' if rebuttal else ''}
- Weigh the arguments, not the number of votes. Give little weight to points that the fact check found false or already addressed.
- Say where the reviewers disagree and which side the evidence supports.
- Do not state a final decision or predict one: fixed rules compute it separately."""
    schema = _object(
        summary={"type": "string", "description": "What the paper does and the overall picture, three to five sentences"},
        strengths=TEXTS,
        decisive_weaknesses={**TEXTS, "description": "Only those that should weigh in the decision, most important first"},
        disagreements={"type": "string", "description": "Empty if there are none"},
        what_would_change={"type": "string", "description": "What the authors could show to change the picture"},
    )
    return prompt, schema


def respond_to_rebuttal(venue: Venue, rules: str, review_: dict, answer: str) -> tuple[str, dict]:
    points = "\n".join(f"{f['id']} [{f['severity']}] {f['claim']}" for f in review_["findings"])
    prompt = f"""You reviewed this paper earlier. The authors have now answered your review. Update your view.

{rules}

Your profile: {review_['profile']['background']}; {review_['profile']['experience']}.
Your scores: {json.dumps(review_['scores'])}, percentile {review_['percentile']}.
Your reasoning: {review_['rationale']}
Your criticisms:
{points}

<author_response>
{answer}
</author_response>

- For each of your criticisms say whether the answer resolves it, partly resolves it, or does not.
- Change a score only because of new evidence or a correction that shows you were wrong. Politeness, promises and repeated claims are not evidence.
- new_evidence: name the evidence or correction that justifies a changed score. Leave it empty if there is none; your scores will then stay the same."""
    schema = _object(
        responses={"type": "array", "items": _object(
            id={"type": "string", "enum": [f["id"] for f in review_["findings"]]}, comment=TEXT,
            status={"type": "string", "enum": ["resolved", "partly", "not resolved"]})},
        new_evidence=TEXT,
        scores=_object(**{k: s.schema() for k, s in venue.scores.items()}),
        percentile={"type": "integer", "minimum": 0, "maximum": 100},
        rationale=TEXT,
    )
    return prompt, schema
