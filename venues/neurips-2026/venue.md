---
id: neurips-2026
name: NeurIPS 2026
full_name: Conference on Neural Information Processing Systems
kind: conference
checked: 2026-12-26
sources:
  - https://neurips.cc/Conferences/2026/ReviewerGuidelines
  - https://neurips.cc/Conferences/2026/MainTrackHandbook
  - https://neurips.cc/Conferences/2026/EvaluationsDatasetsReviewerGuidelines
  - https://neurips.cc/Conferences/2026/CallForPositionPapers
reviewers: 3
rebuttal: true
decider: Area Chair
text_fields:
  paper_summary: Summary
  critical_strengths: Strengths
  critical_weaknesses: Weaknesses
  questions_for_authors: Questions
scores:
  quality: {label: Quality, min: 1, max: 4, levels: {4: excellent, 3: good, 2: fair, 1: poor}}
  clarity: {label: Clarity, min: 1, max: 4, levels: {4: excellent, 3: good, 2: fair, 1: poor}}
  significance: {label: Significance, min: 1, max: 4, levels: {4: excellent, 3: good, 2: fair, 1: poor}}
  originality: {label: Originality, min: 1, max: 4, levels: {4: excellent, 3: good, 2: fair, 1: poor}}
  overall: {label: Overall, min: 1, max: 6, levels: {6: Strong Accept, 5: Accept, 4: Borderline accept, 3: Borderline reject, 2: Reject, 1: Strong Reject}}
  confidence: {label: Confidence, min: 1, max: 5}
overall: overall
decision:
  method: percentile
  accept_rate: 0.257
  accept_rate_note: about 7,900 of 30,709 main-track papers, from third-party trackers
  verdicts: [Oral, Spotlight, Poster, Reject]
  positive: Poster
  negative: Reject
  tiers: {Oral: 0.004, Spotlight: 0.013}
format:
  max_pages: 9
  anonymous: true
  required_sections:
    Paper checklist: Paper Checklist
tracks:
  main:
    name: Main track
  evaluations-datasets:
    name: Evaluations & Datasets
    rules: |
      Review as stringently as the main track. Evaluation itself is the object of study: the paper must say what claims its evaluation or dataset supports, under what assumptions, and with what limits. A dataset paper must explain the evaluative role of the data. Check documentation, access, licence and responsible-data questions. Answering "no" in the checklist is typically not a reason to reject.
  position:
    name: Position papers
    rules: |
      Judge novelty, rigour and significance, but with a wider range of methods than other tracks: reasoning, experiments, analysis or synthesis of the literature can all support the position. Do not ask for experiments if the argument does not need them. Significance means a novel and rigorous contribution to a debate that is, or should be, of current interest to the community. The title, abstract and introduction must state the position. The paper should engage with alternative views. Papers that clearly belong to another track, and literature reviews, do not fit.
types:
  general:
    name: General
  theory:
    name: Theory
    rules: |
      The primary criterion is the correctness of the claims: proofs, lemmas and logic must be sound. Weigh the assumptions against the novelty of the result and the norms of the literature. Experiments are not necessary; do not penalise a theory paper for lacking them. Clarity includes intuition and proof strategy. Significance: new abstractions, or progress on an established problem. Originality: a new proof technique, a synthesis of tools, or a new way to define a problem.
  use-inspired:
    name: Use-inspired
    rules: |
      The use case must be real and come from the needs of users outside the community. Task, methods and metrics must match it. Expect non-standard datasets. Clarity is measured for a machine learning audience. Significance includes impact on the use case, and simple ideas can be very valuable. Originality can be a new combination of existing methods or a new framing, with insight into why the choices work.
  concept-feasibility:
    name: Concept & Feasibility
    rules: |
      A highly novel, high-reward idea whose scope is larger than one paper can validate. Claims must still be strongly supported. The bar for significance and originality is high: the paper should have the potential to change paradigms or practice.
  negative-results:
    name: Negative results
    rules: |
      The negative result must be grounded in deeper analysis, not just an experiment that failed. The bar for significance and originality is high: it must change how the community sees an important question, and be surprising or run counter to a popular belief. The paper does not need to offer a fix.
---

## What this venue values

1. **Quality.** Is the submission technically sound? Are claims well supported by theory or experiments? Are the methods appropriate? Is it a complete piece of work? Are the authors honest about strengths and weaknesses?
2. **Clarity.** Is it clearly written and well organised? Does it give an expert enough information to reproduce the results?
3. **Significance.** Are the results impactful? Will others use the ideas or build on them? Does it advance understanding in a demonstrable way?
4. **Originality.** Does it bring new insights or highlight important properties of existing methods? Is the difference from prior work clear? A new method is not required: new insight from evaluating existing methods, or better efficiency or fairness, is equally valuable.

If you argue that novelty is lacking, name the prior work and the mechanism. Reward authors for being open about limitations. Ask 3-5 questions whose answers could change your opinion.

## What each score means

- Quality, Clarity, Significance, Originality: 4 excellent, 3 good, 2 fair, 1 poor.
- Overall 6, Strong Accept: technically flawless, groundbreaking impact on one or more areas of AI, exceptionally strong evaluation, reproducibility and resources.
- Overall 5, Accept: technically solid, high potential value on at least one sub-area or moderate-to-high impact on more than one, good-to-excellent evaluation.
- Overall 4, Borderline accept: technically solid, reasons to accept outweigh reasons to reject. Use sparingly.
- Overall 3, Borderline reject: technically solid, reasons to reject outweigh reasons to accept. Use sparingly.
- Overall 2, Reject: for instance technical flaws, weak evaluation, inadequate reproducibility.
- Overall 1, Strong Reject: for instance well-known results or unaddressed ethical considerations.
- Confidence 1-5: 5 is absolutely certain and the details were checked, 4 is confident but not certain, 1 is an educated guess.

## What gets papers rejected

Not available yet: this venue's reviews of rejected papers are mostly not public.

## Format rules

- Main text of 9 content pages or fewer, including figures and tables. References, appendices and the checklist do not count.
- The NeurIPS paper checklist is mandatory.
- Double blind. No acknowledgments at submission.
