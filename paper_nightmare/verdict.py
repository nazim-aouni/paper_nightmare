"""Turn the reviews into the venue's verdict with fixed rules. No model is involved.

The rules are not calibrated yet: that needs about 150 papers with known decisions.
"""

from __future__ import annotations

import math
import statistics

from .venues import Venue

# How well a panel separates accepted from rejected papers, as an AUC (0.5 is a coin toss).
AI_AUC = 0.65  # the best AI reviewers in https://arxiv.org/abs/2611.20608
HUMAN_AUC = 0.84  # the mean of the human reviewers, ICLR 2027
MARGIN = 0.12  # smallest uncertainty of the mean percentile; also the width of the borderline zone
FATAL_PENALTY = 0.7  # in log-odds: one confirmed fatal point halves the odds


def _chance(percentile: float, accept_rate: float, auc: float, penalty: float) -> float:
    """Start from the acceptance rate and move it by what the percentile is worth, given the AUC of the panel.

    The percentile is read as a normal score. The two groups of papers are `distance` standard deviations apart.
    """
    normal = statistics.NormalDist()
    distance = math.sqrt(2) * normal.inv_cdf(auc)
    score = normal.inv_cdf(min(0.99, max(0.01, percentile)))
    log_odds = math.log(accept_rate / (1 - accept_rate)) + distance * (score - distance * (0.5 - accept_rate)) - penalty
    return 1 / (1 + math.exp(-log_odds))


def compute(venue: Venue, reviews: list[dict]) -> dict:
    fatal = {f["id"] for r in reviews for f in r["findings"] if f["severity"] == "fatal" and f.get("check") == "true"}
    result = _percentile(venue, reviews, len(fatal)) if venue.decision.method == "percentile" else _criteria(venue, reviews)
    result["calibrated"] = False
    if len({r.get("model") for r in reviews}) < 2:
        result["confidence"] = "low"  # copies of one model agree too easily
    result["scores"] = {key: [r["scores"][key] for r in reviews] for key in venue.scores}
    if fatal:
        result["why"] += f" {len(fatal)} fatal point(s) confirmed by the fact check."
    return result


def _percentile(venue: Venue, reviews: list[dict], fatal: int) -> dict:
    rule = venue.decision
    values = [r["percentile"] / 100 for r in reviews]
    mean, spread = statistics.fmean(values), statistics.pstdev(values)
    threshold = 1 - rule.accept_rate
    penalty = FATAL_PENALTY * min(2, fatal)
    chance = _chance(mean, rule.accept_rate, AI_AUC, penalty)
    margin = max(MARGIN, spread)
    ends = [_chance(m, rule.accept_rate, auc, penalty) for m in (mean - margin, mean + margin) for auc in (0.5, HUMAN_AUC)]
    low, high = min(ends), max(ends)
    # The label only compares the mean percentile with the bar. A fatal point moves it down by one margin.
    distance = mean - threshold - MARGIN * min(2, fatal)
    if distance > MARGIN / 2:
        label, lean = rule.positive, ""
        for tier, share in sorted(rule.tiers.items(), key=lambda t: t[1]):
            if mean >= 1 - share:
                label = tier
                break
    elif distance < -MARGIN / 2:
        label, lean = rule.negative, ""
    else:
        label, lean = "Borderline", rule.positive if distance >= 0 else rule.negative
    return {
        "label": label, "lean": lean, "chance": round(chance, 3), "low": round(low, 3), "high": round(high, 3),
        "confidence": "low" if label == "Borderline" or spread > 0.15 or len(reviews) < 2 else "medium",
        "why": f"On average the reviewers place the paper above {mean:.0%} of submissions. "
               f"The venue accepts about {rule.accept_rate:.0%}, so the bar is near {threshold:.0%}. "
               "AI reviewers predict decisions only weakly, so the chance stays close to the acceptance rate.",
    }


def _criteria(venue: Venue, reviews: list[dict]) -> dict:
    """TMLR: claims supported, some interest, then the recommendations."""
    rule, overall = venue.decision, venue.scores[venue.overall]
    votes = [overall.position(r["scores"][venue.overall]) for r in reviews]
    mean = statistics.fmean(votes)
    failed = [s.label for k, s in venue.scores.items() if k != venue.overall and s.options
              and sum(r["scores"][k] == s.options[-1] for r in reviews) * 2 > len(reviews)]
    serious = any(f["severity"] in ("fatal", "major") and f.get("check") == "true" for r in reviews for f in r["findings"])
    if failed or mean < 0.5:
        label = rule.negative
    elif mean >= 0.8 and not serious:
        label = rule.verdicts[0]
    else:
        label = rule.positive
    split = max(votes) - min(votes)
    why = (f"Most reviewers answered No to: {', '.join(failed)}." if failed
           else "Most reviewers find the claims supported and of interest.")
    return {"label": label, "lean": "", "chance": None, "low": None, "high": None,
            "confidence": "low" if split > 0.5 or 0.4 <= mean < 0.6 or len(reviews) < 2 else "medium",
            "why": f"{why} Recommendations: {', '.join(str(r['scores'][venue.overall]) for r in reviews)}."}
