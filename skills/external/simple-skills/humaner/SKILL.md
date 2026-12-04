---
name: humaner
description: Removes and prevents the signs of AI-generated writing catalogued on Wikipedia's Signs of AI writing page, in English or Turkish, in LaTeX, Markdown, plain text or email. Use it whenever the user asks to humanize, de-AI, clean up or check a text for AI tells or ChatGPT-sounding prose, says a draft sounds like AI, runs /humaner, or asks for a paper section, abstract, referee response, proposal, cover letter or email that must not read as AI-generated. Prefer it over the humanizer skill for academic, technical, LaTeX or Turkish text, because it keeps formal register and academic conventions (hyphenated compound modifiers, passive voice in methods). Includes a scanner script that flags em dashes, AI vocabulary, significance frames, negative parallelisms, participle tails, inline-header lists, chatbot residue, placeholders, tool residue and tracking parameters.
---

# humaner

Rules and a procedure for writing without the signs of AI-generated text, and for removing them from existing text. The rules come from Wikipedia's "Signs of AI writing" page (WikiProject AI Cleanup), rewritten as constraints and adjusted for academic physics writing. `references/sources.md` holds the provenance, the evidence and BibTeX entries; read it only when someone asks why a rule exists or how reliable the signs are.

## Why the rules target functions

The page describes what LLM text looks like. It bans nothing, and humans produce every sign. Its account of the mechanism: generation drifts toward the most probable phrasing, so specific facts give way to statements that would fit almost any topic, set in a small number of rhetorical templates.

Removing the visible markers while keeping the generic content hides the problem without fixing it, and a synonym that does the same job reproduces the sign. Each rule below therefore names a function, for example an evaluation with no fact behind it; the word lists only locate candidates.

## When writing

Apply the rules from the first sentence; retrofitting them afterwards produces stiff text. Before handing over a draft longer than about 150 words, or any file, run the scanner on it when a shell is available, then do the pre-send check at the end of this file. Without a shell, do the pre-send check by hand. The rules cover the deliverable and the chat message that carries it.

## When editing a supplied text

1. Identify the medium (LaTeX, Markdown, plain text, email) and the genre (paper section, abstract, referee response, proposal, chat answer). Both decide which conventions apply.
2. Save pasted text to a file and run `python3 scripts/scan.py FILE`, with the script path taken from this skill's base directory. Treat strong hits as near-certain problems and weak hits as candidates to judge in context.
3. Read the whole text before changing anything. Many problems span sentences, such as an evaluation with nothing behind it or a recap paragraph that repeats the section.
4. Rewrite at the level of the function. Delete unsupported evaluations or replace them with the fact they gesture at, and rebuild templated sentences. Keep the author's terminology, equations, citations, labels and claims.
5. Never invent support. Where a claim needs a number or a source that the text lacks, keep the claim, mark it `[needs source]` or `[needs number]`, and list it under open items. An invented figure is worse than the vague original.
6. Re-run the scanner on the result. Clear every strong hit, and be ready to justify each weak hit that stays (a technical sense, a literal alignment).
7. Return the revised text in its original format (a .tex file comes back as .tex), then a short change log grouped by rule family, then the open items. The change log follows the same rules.

## The rules

### Claims: state what the evidence supports

Every evaluative word needs the fact that justifies it in the same sentence or the one before; without that fact, the word goes. Generic significance is the most reliable tell, because it is what a model writes when it has no specific fact to offer.

1. Attach no significance or symbolism to a fact. Frames to remove: `stands as a testament`, `serves as a reminder`, `plays a vital/significant/crucial/pivotal role`, `marks a turning point`, `reflects broader trends`, `sets the stage for`, `paves the way for`, `leaves an indelible mark`, `deeply rooted`, `enduring legacy`, `evolving landscape`, a figurative `focal point`. Write the fact and its measurable consequence: `rotation plays a crucial role in the Kerr horizon structure` becomes `for a > M (G = c = 1) the Kerr metric has no horizon`.
2. Use no promotional adjectives: `vibrant`, `rich` (figurative), `profound`, `renowned`, `groundbreaking`, `stunning`, `breathtaking`, `nestled`, `in the heart of`, `commitment to`, `must-visit`. Replace each with a property a reader can check.
3. Do not pad with coverage claims (`independent coverage`, `featured in`, `widely cited`, `active social media presence`). If reception matters, give one dated instance with its source.
4. End no sentence with a participle clause that interprets it: `, highlighting`, `, underscoring`, `, reflecting`, `, symbolizing`, `, contributing to`, `, ensuring`, `, fostering`, `, showcasing`, `, encompassing`. A real inference becomes its own sentence with its support. A participle that states a mechanical consequence (`, ensuring convergence of the series`) can stay.
5. Give rhetorical verbs human subjects only. A person can emphasize or argue; a result can show or imply, and then the sentence names the quantity.
6. Name the authority. `experts argue`, `observers note`, `critics say`, `studies show` without a citation, `industry reports`, and `several sources` resting on one get a named source or are cut.
7. Do not comment on the text's own importance (`it is important to note`, `it is worth noting`, `notably`, `importantly`). Placement carries emphasis.
8. End without a formula. `Despite its …, X faces challenges`, `Despite these challenges`, `continues to thrive`, `the future looks bright` and recap paragraphs are deleted; the text stops after its last claim.

### Vocabulary: plain verbs and specific nouns

The words below are search strings. A synonym doing the same job counts as the same violation (`dive into` for `delve into`, `mosaic` for `tapestry`), because readers respond to the function as much as to the spelling.

| Flagged | Write instead |
| --- | --- |
| `additionally` (sentence-initial) | nothing, or `also` inside the sentence |
| `align with` | `agree with`, `match` |
| `boast`, `feature` (meaning "has") | `has` |
| `bolster` | the specific mechanism |
| `crucial`, `pivotal`, `vital`, `key`, `essential` (as intensifiers) | delete, or say what fails without it |
| `delve into` | examine it without announcing it |
| `emphasize`, `highlight`, `underscore`, `showcase` (inanimate subject) | `show`, `state`, or delete |
| `encompassing` | `including`, `covering` |
| `enduring` | the duration |
| `enhance` | `increase` or `improve`, with the amount |
| `foster` | the causal verb that applies |
| `garner` | `get`, `receive` |
| `interplay` | the actual relation (coupling or dependence) |
| `intricate`, `intricacies` | name the complication |
| `landscape` (figurative) | `field`, `literature` |
| `tapestry`, `testament` | delete, and state the evidence |
| `valuable` (`valuable insights`) | state the insight |
| `vibrant` | a property a reader can check |

1. Use `is`, `are` and `has` where they are meant. `serves as`, `stands as`, `functions as`, `represents`, `marks`, `features` and `offers` stay only for literal relations, as when a Hermitian operator represents an observable.
2. Keep one term per referent. Alternating `horizon` and `boundary` for variety tells a technical reader there are two objects.
3. Technical senses are exempt: an energy, potential, string or loss `landscape`; a measured field `enhancement`; an `essential` singularity or spectrum; spins `aligned with` an axis; a cryptographic `key`; a classical `turning point`.

### Sentence templates

A sentence takes its shape from its content; these templates are never the default.

1. No negative parallelism: `not only X but also Y`, `it's not just X, it's Y`, `not X; Y`, `no X, no Y, just Z`. Assert Y. A contrast stays only when a named party holds X, such as a referee or a cited paper.
2. No reflexive triads. A series has the count its content has: two or four is fine, and so is three when there are three.
3. Use `from X to Y` only for the endpoints of a real scale, such as energy or date. Unlike items get a list or a category name.
4. Open with the first claim. No restating the question and no announcing the structure (`Here is a breakdown`, `Let's explore`, `Let's dive in`, `This section examines`). The mathematical idiom `Let us consider` is fine.
5. Close on content. No `In summary`, `In conclusion`, `Overall`, `Ultimately` or `Taken together` paragraph, and no final sentence that repeats the section. A paper's Conclusions section is a genre requirement and stays, but its sentences still carry content.
6. Rebuild the sentence instead of swapping punctuation. The page links em-dash overuse to punched-up clauses and parallelisms; a comma in place of the dash leaves the template standing.

### Register

A deliverable carries no trace of the exchange that produced it, and a chat answer starts and ends on content.

1. No assistant pleasantries or offers: `Certainly`, `Of course`, `Great question`, `You're absolutely right`, `I hope this helps`, `Let me know if`, `Would you like me to`, `Feel free to`, `Here is a`. Write a next step as a recommendation. In an email the user sends as themselves, an ordinary closing request (`let me know if the numbers look right`) is fine.
2. No praise of the question or the idea. Agreement and disagreement each come with their reason.
3. No cutoff or source-gap boilerplate: `as of my last update`, `while specific details are limited`, `not widely documented`, `based on available information`. Name the unknown fact once, with where it was sought, and move on.
4. No self-reference or refusal text (`As an AI language model`) in a deliverable. A policy limit gets one plain sentence saying what was left out.
5. No unfilled templates: `[Your Name]`, `INSERT_URL`, `2025-xx-xx`, `_____`. Fill each slot or list it as an open question.
6. No letter framing outside letters: subject lines and salutations stay out of reports and answers.
7. One register per document. An abrupt change of style inside a text is itself a sign.
8. Keep formal genres formal. Adding humor or deliberate roughness to papers, proposals, referee responses or institutional letters trades one tell for a register error.

### Formatting and typography

Formatting marks structure the content already has; it adds no emphasis by default.

1. Bold: none in running text. It is allowed for a term at its definition and for one safety warning per document.
2. No inline-header lists (`- **Term:** explanation`, or `\item \textbf{Term:}` in LaTeX). Items that share attributes go in a table; rules and steps go in a numbered list of full sentences.
3. Lists hold parallel, countable items; an argument stays in prose.
4. Headings in sentence case. Use title case only where the venue's house style requires it; publishers differ, so the journal's guide decides.
5. No emoji.
6. No em dash in prose: use a comma, colon, semicolon, parentheses or a new sentence. A spaced en dash or a spaced double hyphen used as a parenthetical dash counts as the same thing. En dashes stay where typography needs them: eponymous compounds (Kerr–Taub–NUT, Reissner–Nordström) and numeric ranges (pp. 5342–5373). In LaTeX, `--` gives the en dash, and `---` does not appear.
7. Quotation marks follow the medium. Plain text (chat, code, Markdown, email) takes straight quotes. LaTeX opens with two grave accents and closes with two apostrophes, and typeset Turkish keeps one typographic style throughout. Never mix styles within a document.
8. Markup belongs to its medium: no Markdown syntax in LaTeX source or in email.

### Sources and citations

A reference appears only after two checks: the work exists as cited, and it supports the sentence it is attached to.

1. Resolve every identifier (DOI, arXiv ID, ISBN, URL) before citing it. A reference recalled from memory and not yet checked is labeled unverified.
2. A citation supports its own sentence. Remove tangential references and bibliography entries the text never cites.
3. Strip tool residue: `turn0search0`, `contentReference[oaicite:0]`, `oai_citation`, `citeturn`, `[attached_file:1]`, `[web:1]`, `grok_card` tags, orphan `[^1]` markers.
4. Strip tracking parameters from URLs: any `utm_` parameter (`utm_source=chatgpt.com` is the common one), Wikipedia's `wprov` share tag, `fbclid`, `gclid`.
5. Use real dates, with no `xx` placeholders in access dates or years.
6. Link to the item itself, such as its DOI or arXiv abstract page, never to a homepage.

## Conventions that look like signs and stay

The signs were collected from Wikipedia prose, and academic physics has conventions that resemble some of them. Removing these introduces errors a referee will notice.

1. En dashes in eponymous compounds and numeric ranges.
2. The serial comma. Pew Research tracks it as a web-text marker, but Chicago style recommends it, and dropping it breaks house style.
3. Hyphens in compound modifiers before a noun (`second-order transition`, `near-horizon geometry`).
4. Passive voice where the agent does not matter, as in methods passages.
5. Hedges that encode real uncertainty. State the uncertainty once and specifically (`the bound assumes a ≪ M`), and cut generic hedge chains (`may potentially`, `could possibly`).
6. Title case where the venue requires it.

If the humanizer skill is also installed, prefer this skill for academic, technical, LaTeX or Turkish text. Humanizer's pattern 26 removes hyphens from compound modifiers, and its pattern 13 rewrites passive voice. Its personality section adds first-person opinion and deliberate mess, which suits blog posts and damages formal prose.

## Turkish text

The rules are functional, so they carry over to Turkish; the English word table does not. For Turkish text, use the `humanertr` skill when it is installed: it has a tiered Turkish lexicon, `İ`/`ı` case folding, suffix-aware matching and register handling (academic, official, general).

Without `humanertr`, `scripts/scan.py` adds a short set of Turkish rules when Turkish letters are frequent, or with `--lang tr`. They cover significance frames (`önemli bir rol oynamaktadır`), rhetorical verbs (`altını çizmektedir`, `ışık tutmaktadır`), negative parallelism (`sadece X değil, aynı zamanda Y`), sentence-initial connectors (`Ayrıca`, `Bu bağlamda`, `Sonuç olarak`) and inflated descriptors. The page covers English only, so these are extrapolations; treat them as candidates for judgment, since several also occur in careful human Turkish prose.

## Scanner

`scripts/scan.py` reports surface markers with line and column. It blanks out code, math, URLs, comments, verbatim environments, macro definitions and LaTeX reference commands before matching, so equations and labels do not trigger hits.

```
python3 scripts/scan.py draft.tex
python3 scripts/scan.py --lang tr bildiri.tex
python3 scripts/scan.py --json notes.md
python3 scripts/scan.py --format md -     # read standard input
python3 scripts/scan.py --list-rules
```

| Severity | Meaning |
| --- | --- |
| `strong` | near-certain tell; rebuild the sentence |
| `weak` | candidate; judge it in context, since technical senses are exempt |
| `check` | prompt for the manual check (triads, heading case, quote style) |

The exit status is 1 when any strong hit remains. A clean scan does not certify the prose: the scanner sees surface markers only, and unsupported claims written in plain words still need a reading.

## Pre-send check

Run this on every draft before it goes out. Fix a hit by rebuilding the sentence; a punctuation swap leaves the pattern in place.

1. Run the scanner, or search by hand for `—` and the vocabulary table's words.
2. Search for `not only`, `not just`, `it's not` and `isn't just`.
3. Read every sentence that ends in an `-ing` clause, and delete the clause if it interprets.
4. Count bold spans and list items that open with a bold label. Expect zero.
5. Compare each group of three with the count the content actually has.
6. Read the first and last sentences. The first makes a claim; the last carries content, with no recap and no offer.
7. Check each evaluative word for the fact beside it.
8. Resolve every reference and URL, then strip tracking parameters and tool residue.
9. Check heading case and quote style against the target medium.
