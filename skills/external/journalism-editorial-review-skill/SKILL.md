---
name: journalism-article-review
description: >
  Comprehensive editorial review skill for newspaper and news blog articles written by journalists.
  Use this skill whenever a journalist, editor, or writer asks you to review, audit, check, proofread,
  or critique a news article, news story, blog post, op-ed draft, or journalistic piece. Triggers on
  phrases like "review my article", "check this story", "fact-check this", "is this ready to publish",
  "edit my piece", "proofread this news story", or any time an article or news text is pasted into the
  conversation for feedback. Runs up to 6 review modules depending on the request.
---

# Journalism Article Review

A full-suite editorial review workflow for news articles and journalism content. This skill coordinates
six review modules and produces a structured report that helps journalists and editors catch problems
before publication.

## Review modules

| # | Module | What it checks | Reference file |
|---|--------|---------------|----------------|
| 1 | **Claims audit** | Factual assertions, statistics, dates, quotes, causation | `references/claims-audit.md` |
| 2 | **Source credibility** | Source reliability, digital content verification, document trails | `references/source-credibility.md` |
| 3 | **Attribution audit** | Unattributed quotes, unsourced stats, vague collective references | `references/attribution-audit.md` |
| 4 | **Writing authenticity** | AI-generated language patterns, clichés, structural tells | `references/writing-authenticity.md` |
| 5 | **Publication risk** | Defamation exposure, privacy issues, source protection, copyright | `references/publication-risk.md` |
| 6 | **Copy editing** | Grammar, spelling, punctuation, clarity, journalistic style | `references/copy-editing.md` |

---

## How to run a review

### Step 1 — Determine scope

Ask the user (or infer from context) which modules to run. Defaults:

- **Full review**: All 6 modules — use when article is near-publication
- **Quick check**: Modules 3, 4, 6 — attribution + authenticity + copy editing
- **Fact-check only**: Modules 1 + 2
- **Legal pass**: Module 5 only
- **Custom**: User specifies

### Step 2 — Load relevant reference files

Before running each module, read the corresponding reference file. Don't rely on memory.

```
Module 1 → read references/claims-audit.md
Module 2 → read references/source-credibility.md
Module 3 → read references/attribution-audit.md
Module 4 → read references/writing-authenticity.md
Module 5 → read references/publication-risk.md
Module 6 → read references/copy-editing.md
```

### Step 3 — Work through the article systematically

Apply the checklists and frameworks from each reference file. Flag issues with direct quotes from the article where possible, not just vague line references.

### Step 4 — Produce the review report

Use the output format below.

---

## Output format

```
# Article Review Report
**Article:** [title or opening line]
**Reviewed:** [date]
**Modules run:** [list]

---

## 1. Claims Audit
[PASS / ⚠️ FLAGS FOUND]
[List claims that need verification, with reasoning]

## 2. Source Credibility
[PASS / ⚠️ FLAGS FOUND]
[List sources whose credibility is unclear or unverifiable]

## 3. Attribution Audit
[PASS / ⚠️ FLAGS FOUND]
[List unattributed quotes, statistics, or vague references — with the exact text]

## 4. Writing Authenticity
[PASS / ⚠️ FLAGS FOUND]
[List detected AI-pattern phrases with suggested replacements]

## 5. Publication Risk
[PASS / ⚠️ FLAGS FOUND]
Risk level: [LOW / MEDIUM / HIGH]
[List flagged statements with risk category and recommended action]

## 6. Copy Editing
[PASS / ⚠️ FLAGS FOUND]
[List errors and style issues with specific fixes]

---

## Overall Assessment
**Publication readiness:** [Ready / Minor fixes needed / Significant work needed / Not ready]
**Priority actions:**
1. [Most critical]
2. [Next]
3. [Continue as needed]
```

---

## Reviewer notes

- **Non-blocking**: All flags are advisory. The journalist and editor decide what to act on.
- **Context matters**: Explain *why* something is flagged, not just *that* it is.
- **Opinion pieces**: Adjust modules 1–3 — fact-checking opinion differs from fact-checking news.
- **Tone**: Constructive, not adversarial. The goal is a better published piece.
