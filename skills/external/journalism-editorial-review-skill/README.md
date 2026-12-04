# AI Editor for your newsroom

A Claude Skill for editorial review of news articles and journalism content. Paste an article, run the review, get a structured report — covering everything from fact-checking to defamation risk to AI-generated language — before it publishes.

Built for journalists, copy editors, and newsroom editors who want consistent, contextual AI-assisted review without starting from a blank prompt every time.

---

## What it does

The Skill runs up to six review modules against any article you provide. Each module is independent — you can run all six for a full pre-publication pass, or pick only the ones the story warrants.

| Module | What it checks |
|---|---|
| **Claims audit** | Factual assertions, statistics, dates, quotes, and causal links — prioritised by consequence |
| **Source credibility** | Whether named sources can be independently verified; conflicts of interest; digital content provenance |
| **Attribution audit** | Unattributed quotes, unsourced statistics, vague collective references ("experts say", "critics argue") |
| **Writing authenticity** | AI-generated language patterns — specific words, phrases, and structural tells |
| **Publication risk** | Defamation exposure, privacy concerns, source protection, pre-trial publicity, copyright |
| **Copy editing** | Grammar, spelling, punctuation, clarity, journalistic style conventions |

All flags are advisory. Editorial decisions stay with the journalist and editor.

---

## File structure

```
journalism-article-review/
├── SKILL.md                          ← Entry point and orchestrator
└── references/
    ├── claims-audit.md
    ├── source-credibility.md
    ├── attribution-audit.md
    ├── writing-authenticity.md
    ├── publication-risk.md
    └── copy-editing.md
```

`SKILL.md` is the coordinator. It tells Claude which modules exist, when to run them, and what format to produce. The `references/` files are loaded on demand — Claude only reads the modules relevant to the review being run.

---

## Setup

### Requirements

- A Claude account (claude.ai)
- No coding knowledge required

### Install

**Option A — Install the packaged Skill**

1. Download `journalism-article-review.skill`
2. In Claude, go to **Settings → Skills**
3. Click **Install from file** and select the `.skill` file
4. The Skill is now active in your Claude sessions

**Option B — Set it up manually**

1. Clone or download this repository
2. In Claude, go to **Settings → Skills → New Skill**
3. Upload the `journalism-article-review/` folder, or paste the contents of `SKILL.md` into the Skill editor
4. Save

---

## Usage

Once installed, trigger a review by pasting your article into Claude and using any of these phrases:

```
Review my article before I file it.
Can you fact-check this piece?
Is this ready to publish?
Run a full editorial review.
Check this for legal risk.
Quick copy edit before deadline.
```

Claude will confirm which modules it is running and produce a structured **Article Review Report** with a publication-readiness verdict and prioritised action list.

### Scoped reviews

You do not have to run all six modules every time. Ask for only what the story needs:

| Situation | What to ask for |
|---|---|
| Breaking news on deadline | "Quick copy edit only" |
| Story with serious allegations | "Run claims audit and publication risk" |
| Suspected AI-assisted draft | "Check for AI writing patterns" |
| Feature nearing publication | "Full review" |

---

## Customising for your publication

The Skill works out of the box, but it works significantly better once you encode your publication's specific standards. Open the relevant file in `references/` and add:

- **`copy-editing.md`** — your house style guide rules, banned phrases, preferred usage
- **`publication-risk.md`** — your jurisdiction, any categories of claim your legal team has flagged, your publication's attribution standards
- **`writing-authenticity.md`** — any additional language patterns your editors have flagged internally
- **`claims-audit.md`** — subject-specific verification standards for your core beats

The more institutional knowledge you encode, the less Claude is working from generic principles — and the more it is working from yours.

---

## Review output format

Every full review produces a report in this structure:

```
# Article Review Report
Article: [title or opening line]
Reviewed: [date]
Modules run: [list]

1. Claims Audit          — PASS / ⚠️ FLAGS FOUND
2. Source Credibility    — PASS / ⚠️ FLAGS FOUND
3. Attribution Audit     — PASS / ⚠️ FLAGS FOUND
4. Writing Authenticity  — PASS / ⚠️ FLAGS FOUND
5. Publication Risk      — PASS / ⚠️ FLAGS FOUND  [LOW / MEDIUM / HIGH]
6. Copy Editing          — PASS / ⚠️ FLAGS FOUND

Overall Assessment
Publication readiness: [Ready / Minor fixes needed / Significant work needed / Not ready]
Priority actions: [ordered list]
```

---

## Contributing

If you improve a module for your publication's context and want to share it, open a pull request against the relevant file in `references/`. Improvements to the generic baseline — better checklists, clearer examples, additional flag patterns — are welcome.

---

## Licence

Released under the MIT Licence. Adapt freely for your newsroom.
