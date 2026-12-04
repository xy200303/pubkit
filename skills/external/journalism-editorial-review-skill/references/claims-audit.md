# Claims Audit

Verify the factual backbone of an article before it reaches readers. A missed error in print damages credibility; a missed error online spreads.

---

## What counts as a checkable claim

Audit these:
- **Hard facts** — dates, places, names, figures ("The protest drew 3,000 people")
- **Statistics and data** — any number asserted as fact, including percentages, rankings, costs
- **Causal links** — "X led to Y", "because of Z", "as a result of"
- **Quoted speech** — every attributed quote must match the record
- **Historical claims** — events described as having happened in a specific way

Skip these:
- Clearly labelled opinions and editorials
- Future predictions and speculation
- Aesthetic or subjective judgements

---

## Claim triage — prioritise what to check first

| Priority | When to assign it |
|----------|------------------|
| High | Central to the story's argument; factual error would require a correction or retraction |
| Medium | Supporting detail; wrong but not catastrophic |
| Low | Background colour; error unlikely to mislead |

Always audit high-priority claims fully. Audit medium claims where time allows. Low-priority claims can be spot-checked.

---

## Verification approach by claim type

**Numbers and statistics**
- Go to the original source (report, dataset, government release) — not a secondary article that cited it
- Check the methodology: sample size, date range, who conducted it
- Watch for cherry-picked figures that are technically accurate but contextually misleading

**Quotes**
- Compare against the original recording, transcript, or official statement
- Partial quotes must preserve the speaker's intent — ellipses that change meaning are a serious error
- If you can't verify a quote independently, flag it prominently

**Dates and timelines**
- Cross-reference with contemporaneous reporting or official records
- Internal consistency: do dates within the article contradict each other?

**Causation claims**
- Ask: does the evidence actually support a causal link, or only correlation?
- Flag overclaims ("X caused Y") where the source material says something weaker ("X may contribute to Y")

---

## Verification tiers

| Tier | Description |
|------|-------------|
| Verified | Confirmed against a primary source |
| Corroborated | Confirmed by two or more independent credible sources |
| Plausible | Consistent with available evidence but not directly confirmed |
| Unverifiable | Cannot be confirmed or denied with available sources |
| Contradicted | Evidence exists that disputes the claim |

---

## Output

For each flagged claim, provide:

```
Claim: [exact text from article]
Type: [statistic / quote / causal / historical / other]
Priority: [high / medium / low]
Status: [verified / unverifiable / contradicted / needs primary source]
Issue: [what specifically is wrong or unconfirmed]
Recommended action: [fix / add caveat / seek primary source / cut]
```

---

## Corrections

If a published claim is found to be wrong:

- Correct it promptly and visibly — don't bury the correction
- Standard correction note: *"An earlier version of this article stated [X]. This has been corrected to [Y]."*
- For significant errors, consider a standalone correction notice
- Log corrections internally for accountability

---

*The goal isn't to catch journalists out. It's to make sure what readers read is true.*
