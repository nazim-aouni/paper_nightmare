---
id: iclr-2027
name: ICLR 2027
full_name: International Conference on Learning Representations
kind: conference
checked: 2026-12-26
sources:
  - https://iclr.cc/Conferences/2027/ReviewerGuidelines
  - https://iclr.cc/Conferences/2027/AuthorGuidelines
  - https://iclr.cc/Conferences/2027/AreaChairGuidelines
reviewers: 3
rebuttal: true
decider: Area Chair
text_fields:
  paper_summary: Paper summary
  critical_strengths: Critical strengths
  critical_weaknesses: Critical weaknesses
  questions_for_authors: Questions for authors
scores:
  soundness: {label: Soundness, min: 1, max: 3}
  presentation: {label: Presentation, min: 1, max: 3}
  informativeness: {label: Informativeness, min: 1, max: 3}
  rating: {label: Rating, min: 1, max: 4}
  confidence: {label: Confidence, min: 1, max: 4}
overall: rating
decision:
  method: percentile
  accept_rate: 0.33
  accept_rate_note: 10,895 of 32,951 decided papers (withdrawn and desk-rejected papers left out)
  verdicts: [Accept, Conditional Accept, Reject]
  positive: Accept
  negative: Reject
format:
  max_pages: 9
  anonymous: true
  required_sections:
    AI use statement: AI us(e|age)|(use|usage) of (generative AI|AI|LLM|large language)|LLM usage
  uncounted_sections: ETHICS STATEMENT|REPRODUCIBILITY STATEMENT|AI USE STATEMENT|.{0,20}GENERATIVE AI USE|LLM USAGE.{0,20}
tracks:
  main: {name: Main track}
types: {}
---

## What this venue values

A review decides whether the submission brings sufficient value to the community and contributes new knowledge. Answer four questions, in this order:

1. What specific question or problem does the paper tackle?
2. Is the approach well motivated and well placed in the literature?
3. Does the paper support its claims? Results, theoretical or empirical, must be correct and scientifically rigorous.
4. What is the significance of the work? Does it contribute new knowledge and sufficient value? This does not necessarily require state-of-the-art results.

Also:
- Be rigorous: check the arguments behind the main claims.
- Be open-minded: not all work needs to compete on a leaderboard. Ask whether the results are interesting or surprising to a broad audience.
- Be concise: discuss only points that are likely to influence the final accept or reject decision. Leave out typos, peripheral citations and optional extra experiments.

## What each score means

The official form's wording for each level is not public, so use the way human reviewers used the scales (125,613 initial reviews of ICLR 2027):

- Rating 1-4: 1 was given in 19% of reviews, 2 in 57%, 3 in 22%, 4 in 2%. 1 is a clear reject, 2 leans to reject, 3 leans to accept, 4 is an exceptional paper.
- Soundness 1-3: 1 in 19%, 2 in 67%, 3 in 14%.
- Presentation 1-3: 1 in 11%, 2 in 51%, 3 in 38%.
- Informativeness 1-3 (new knowledge and value for the community): 1 in 18%, 2 in 74%, 3 in 9%.
- Confidence 1-4: 1 in 2%, 2 in 31%, 3 in 51%, 4 in 17%.

## What gets papers rejected

Learned from a sample of 220 meta-reviews of rejected papers and 60 of accepted papers. None of them belongs to the test set.

**Reasons that decided rejections (shares are rough judgement estimates, not a strict tally, and overlap)**

- **Source of the gain not isolated (~45%).** Ablations, matched controls or equal budgets were missing, or simpler variants did as well.
- **Limited novelty (~40%).** The method combined or lightly adapted known parts, or the benchmark repackaged existing resources.
- **Evaluation too narrow (~30%).** Few datasets, models, tasks or seeds, toy settings, or nothing matching the motivating use case.
- **Gains small or inconsistent (~25%).** Improvements sat within noise, varied by setting, or did not justify added cost.
- **Measurement or protocol not trustworthy (~20%).** Problems included unvalidated judges or metrics, confounded comparisons, test-set selection, leakage risk or thin statistics.
- **Claims outran evidence (~20%).** Mechanistic, theoretical or practical claims went beyond what was shown, or theory did not match the implementation.
- **Weak or missing baselines (~18%).** Simple alternatives or close recent methods were absent or handicapped.
- **Unclear writing or specification (~12%).** Reviewers could not follow or reproduce the work.
- **Rebuttal exposed errors or rewrote the paper (~8%).** Corrected results or narrowed claims needed fresh review.

Unanswered reviews usually left these concerns standing.

**What did not sink accepted papers**

- **Modest novelty.** Known parts were accepted when the problem was useful and controlled evidence showed a clear benefit, insight or resource.
- **Limited scope.** Narrow model coverage, simple theoretical settings or untested transfer were tolerated if claims could be bounded accordingly.
- **Open questions about mechanism.** Area chairs accepted uncertain explanations when the main empirical effect was solid, and often asked for softer wording.
- **Residual practical or experimental gaps.** Compute cost, few seeds, imperfect baselines or imperfect reliability were survivable after a rebuttal added strong controls. Some such papers were only marginal accepts.
## Format rules

- Main text of 9 pages or fewer at submission (10 during the discussion and for the final version). References, appendices and the ethics, reproducibility and AI use statements do not count. Over the limit means desk rejection.
- An AI use statement is required.
- Double blind: revealing an author's identity in the paper or the supplementary material means desk rejection.
