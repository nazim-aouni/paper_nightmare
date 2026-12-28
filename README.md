# Paper Nightmare

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

**Get your paper reviewed before the real reviewers see it.**

Paper Nightmare simulates a venue's peer review on your own draft. Upload the paper, choose a venue, and get separate reviews, a meta-review, a simulated verdict and a sorted list of what to fix. It runs on your computer, with the AI models you choose.

> **Use it on your own papers only.** A paper you were asked to review is confidential, and most venues restrict AI in official reviews.

## Features

- **Venue-specific reviews.** Forms, score scales and criteria for ICLR 2027, NeurIPS 2026 (three tracks, five paper types) and TMLR. Only these three venues are covered for now. More will be added over time.
- **Three independent reviewers.** Set each one's model, background, experience and focus, or leave them on automatic.
- **Fact-checked criticisms.** Another model tries to refute each point, and code looks for every quote in your paper.
- **Fix list.** Duplicate points are merged, then sorted by severity or by what to do: fix the text, do new work, state a limit, make it clearer, or ignore.
- **Related work.** Finds the closest papers through OpenAlex, Semantic Scholar and arXiv, and says how yours differs.
- **Rebuttal.** Answer the reviewers and compare the scores and verdict before and after.
- **Pre-submission checks.** Page limit, anonymity, required sections, broken references, and hidden text aimed at AI reviewers.
- **Cost control.** Shows the cost of each review and supports a monthly limit per model. A stopped review continues without repeating finished steps.

## Installation

You need Python 3.11 or later.

```bash
git clone https://github.com/nazim-aouni/paper_nightmare.git
cd paper_nightmare
python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e .
paper-nightmare serve
```

The interface opens at http://127.0.0.1:8321 and accepts connections from your computer only.

## Review a paper

1. **Connect a model.** Open **Models** and add an API key, or use one of the other options [below](#models).
2. **Start a review.** Click **New review** and add your paper: PDF, LaTeX (`.tex` or `.zip`), Markdown or plain text. Scanned PDFs are not supported.
3. **Choose the venue.** Select the track and paper type if the venue has them.
4. **Adjust the panel (optional).** Choose the reviewers' models and profiles, the format check, and the extra pass for missed problems.
5. **Read the results.** Start with **What to fix**, then read **Summary**, **Reviews** and **Related work**.
6. **Respond.** Write your answers under **Rebuttal**, or click **Download report** to save everything as Markdown.

In our tests with Claude, most papers took 3 to 7 minutes and cost $1 to $3 at API prices.

You can do the same from the command line:

```bash
paper-nightmare models                                    # list the models that are ready
paper-nightmare review draft.pdf --venue iclr-2027 --out report.md
paper-nightmare review draft.pdf --venue neurips-2026 --type theory --prechecks warn --finder
paper-nightmare continue <run-id>                         # continue a stopped review
```

## Models

| Option | What you need | Good to know |
|---|---|---|
| Anthropic, OpenAI, Google | API key | Paid per use |
| Google AI Studio free tier, OpenRouter free models | Free API key | The provider may keep your paper, so these work only if you mark it as public |
| Claude Code | `claude` installed and signed in | Uses your own subscription and pauses at 80% of a usage window |
| Ollama | A local model | Free and private, but small models write weak reviews |

You can also put the keys in a `.env` file: copy `.env.example`. With several providers, automatic mode gives each reviewer a model from a different company.

**Privacy.** Papers, reviews and keys saved in the app stay in the local `data/` folder, unencrypted. Your paper goes only to the model providers you choose. The related-work search sends short keyword queries, not your text. Claude Code also adds your account email to what the model sees. Use an API key to avoid this.

## Why Paper Nightmare

| Common in AI review tools | Paper Nightmare |
|---|---|
| One generic review form | The venue's own form, scales and criteria, with sources and the date they were checked |
| One model plays every reviewer, so agreement looks like proof | A different company's model for each reviewer when you have several, and a warning when you do not |
| Criticisms are shown as they come | Each point is challenged by another model, and quotes missing from the paper are flagged |
| Reviews merged into one, hiding disagreement | Every review stays visible, next to a merged list where code checks that no point is lost |
| AI reviewers debate, or give in to a polite rebuttal | Reviewers work alone, and a score moves only if the reviewer names new evidence |
| A confident score from a model | A verdict from fixed, readable rules, with a confidence level and, for conferences, a range of chances |
| A hosted service with its own model and price | Open source, on your computer, with your choice of models |

## Accuracy and limits

**Treat the verdict as a rough guide. The fix list is the useful part.** The verdict is not calibrated yet. In a first test on ten ICLR 2027 papers, it matched the real decision for 4 of 10 and was too strict: it accepted none of the five accepted papers.

- The fact checker confirmed about 97% of the criticisms in that test, so judge each point yourself.
- The related-work search reads abstracts only and can miss papers.
- Only Claude, through Claude Code, has been tested on full papers. The API connections have been tested only against simulated servers.

To repeat the test, run `paper-nightmare testset fetch`, then `testset run` and `testset results`.

## Add a venue

More venues are on the way, and you can add your own. Copy a file such as `venues/iclr-2027/venue.md` into a new folder and edit it. It holds the form, scales, tracks, format limits and reviewing criteria. No code is needed.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Issues and pull requests are welcome.

## License

[MIT](LICENSE)
