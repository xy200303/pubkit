# Attribution Audit

Every factual claim that isn't common knowledge needs a clear answer to the reader's implicit question: *says who?* This module checks that the article answers that question consistently.

---

## What needs attribution

### Quoted speech
Any words inside quotation marks must be attached to the person who said them — no exceptions.

```
❌  "We will not back down on this."
✅  "We will not back down on this," the minister said.
```

### Statistics and numerical claims
Every figure needs a named source. "Most", "many", "the majority" are not figures — they're weasel words.

```
❌  Crime in the area has fallen by a third.
✅  Crime in the area has fallen by a third, according to annual Metropolitan Police figures.

❌  Most residents oppose the development.
✅  62% of surveyed residents opposed the development, per a council-commissioned poll of 800 households.
```

### Factual assertions that aren't common knowledge
Anything a reader could reasonably question needs a source attached to it.

```
❌  The company has been operating at a loss for several years.
✅  The company reported losses in each of the past four financial years, according to filings with Companies House.
```

---

## Patterns that always need attention

| Pattern | Problem |
|---------|---------|
| `"Experts say..."` | Which experts? Named, with credentials |
| `"Critics argue..."` | Who specifically? |
| `"Studies show..."` | Which study? Published where? When? |
| `"Sources claim..."` | Are these on record? If anonymous, what's their basis for knowing? |
| `"It is believed that..."` | By whom? This construction hides accountability |
| `"Reports suggest..."` | Cite the reports |

---

## What doesn't need attribution

Some claims are self-evidently true or are the reporter's own direct observation — these don't need a source:

- Universally accepted facts ("Water boils at 100°C at sea level")
- Things the reporter directly witnessed and is reporting in their own voice ("The crowd fell silent")
- The geographical or physical description of a location the reporter visited
- Well-established historical consensus

The test: would a reasonable reader ask "how do you know that?" If yes, attribute it.

---

## Common attribution verb problems

"Said" is almost always the right verb. Departing from it changes the meaning:

| Verb | What it implies | Use it when... |
|------|----------------|---------------|
| said | Neutral | Default; almost always appropriate |
| claimed | Scepticism about the truth | You're explicitly signalling doubt — use carefully |
| admitted | Implies reluctance or guilt | Only when there's genuine admission of wrongdoing |
| revealed | Implies surprising disclosure | Only when information was genuinely withheld before |
| stated | Formal/official register | Fine for official statements |
| argued | Presenting a position | Good for opinion or contested claims |

Avoid: *blasted, slammed, hit out at, insisted, maintained* — these are tabloid tics that editorialise.

---

## Output format

```
⚠️ Attribution audit findings:

- "[exact text]" — [what's missing: speaker / source / study name / etc.]
- "[exact text]" — "[verb used]" implies [what] — consider replacing with "said"

[Count] attribution issues found.
```

If none: `✅ Attribution audit: No issues found.`

---

## Not applicable to

- Opinion and first-person columns where the author is the declared voice
- Clearly labelled analysis pieces where the journalist's own assessment is the point
- Satire
