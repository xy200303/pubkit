# Writing Authenticity

Readers can sense when prose wasn't written by a person — even if they can't name why. This module flags language patterns that signal AI generation or hollow corporate writing, both of which erode the voice and credibility of journalism.

---

## Why this matters

News writing should sound like a person who knows things and cares about them. AI-generated text tends to hedge, inflate, and perform enthusiasm rather than convey it. A byline carries an implied promise: a human being reported and wrote this. Prose that betrays that promise damages trust.

---

## Words to flag

These appear at a disproportionately high rate in AI-generated text. Flag when found; suggest a plain alternative.

| Flagged word | Why it's a tell | Try instead |
|---|---|---|
| *delve* | AI's favourite verb for "look at" | examine, explore, look into, dig into |
| *realm* | Abstract filler for "area" or "field" | field, area, domain, world |
| *tapestry* | Metaphor for complexity that means nothing | [say what the complexity actually is] |
| *synergy* | Corporate buzzword with zero information content | [describe the actual relationship] |
| *leverage* (as verb) | Management-speak for "use" | use, draw on, apply |
| *utilize* | Formal substitute for "use" that adds nothing | use |
| *robust* | Lazy intensifier | strong, thorough, detailed — or just cut it |
| *seamless* | Implies smoothness without evidence | [describe what's actually smooth about it] |
| *holistic* | Often meaningless qualifier | [say what it covers, specifically] |
| *nuanced* | Tells rather than shows | [demonstrate the nuance instead] |
| *multifaceted* | Inflated synonym for "complex" | complex, layered — or just show the facets |
| *paradigm* | Rarely appropriate outside academic writing | model, approach, system, pattern |

---

## Phrases to flag

### Throat-clearing openers (delete entirely)
These delay the actual point and signal an AI warming up:
- *"It's important to note that..."*
- *"It's worth mentioning that..."*
- *"In today's [adjective] landscape..."*
- *"Without further ado..."*
- *"Let's take a closer look at..."*

### Hollow hedges (tighten or cut)
- *"At the end of the day..."*
- *"When it comes to..."*
- *"In terms of..."*
- *"With that being said..."*
- *"That being the case..."*

### False enthusiasm
AI tends to editorially celebrate information it has just stated:
- *"This is a game-changer"* — if it is, show why; don't declare it
- *"...and that's a good thing!"* — editorialising dressed as conclusion
- *"This is huge"* — vague and breathless
- *"Here's the thing:"* — performative intimacy

---

## Structural tells

| Pattern | Problem | Fix |
|---------|---------|-----|
| Lists of near-synonyms | "a comprehensive, thorough, and robust review" | Pick one word |
| The "Not just X — it's Y" construction | Fake rhetorical drama | Just say Y |
| "Fundamentally transforms" | Overclaim + filler verb | [say what specifically changed] |
| Title Case in mid-article subheadings | Headline formatting bleed | Use sentence case |
| Excessive em-dash stacking | Four em-dashes per paragraph reads as AI pacing | Use sparingly, for genuine parenthetical |
| Passive constructions stacked in sequence | Obscures the who and the what | Rewrite with active subjects |

---

## Output format

```
⚠️ Writing authenticity flags:

- "[exact phrase]" — [why it's flagged] → [suggested replacement or action]

[n] patterns found. These may indicate AI-generated or heavily AI-edited prose.
```

If none: `✅ Writing authenticity: No AI-pattern language detected.`

---

## Scope

- Only flag prose sections — not headlines, standfirsts, data tables, or quoted speech
- Don't flag external quotes that happen to use these words (the source said it, not the journalist)
- Use judgment: one instance of "robust" in a technical context is different from five across a 600-word piece
