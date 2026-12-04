---
name: humanertr
description: Removes and prevents the signs of AI-generated writing in Turkish text (academic papers, özet and abstract pairs, resmî yazışma, e-posta, rapor, blog), in LaTeX or XeLaTeX, Markdown or plain text. Use it whenever the user asks to make Turkish text more natural or human, to clean AI traces from it ("Türkçe metni doğallaştır", "yapay zekâ izlerini temizle", "ChatGPT gibi yazıyor", "yapay zekâ yazısı gibi duruyor"), to check a Turkish draft for AI tells, runs /humanertr, or asks for Turkish writing that must not read as AI-generated. It adapts the English humaner rules to Turkish, covering calques such as "önemli bir rol oynamaktadır", rhetorical verbs with inanimate subjects, -erek/-arak converb tails, "sadece X değil, aynı zamanda Y" parallelism, chat residue and placeholders. It keeps formal Turkish conventions (passive voice, -maktadır, official letter formulae, TDK and APA 7 habits).
---

# humanertr

Rules and a procedure for writing Turkish without the signs of AI-generated text, and for removing them from existing Turkish text. The functions come from Wikipedia's "Signs of AI writing" page, which covers English only. The Turkish candidate lists are extrapolations, tiered by confidence in `references/lexicon-tr.md`. Read `references/sources.md` only when someone asks why a rule exists or how reliable the signs are.

## Why the rules target functions

The page describes what LLM text looks like. It bans nothing, and humans produce every sign. Generation drifts toward the most probable phrasing, so specific facts give way to statements that would fit almost any topic, set in a few rhetorical templates.

Removing the visible markers while keeping the generic content hides the problem, and a synonym that does the same job reproduces the sign (`ışık tutmaktadır` swapped for `aydınlatmaktadır`). Each rule names a function; the lexicon only locates candidates.

Turkish adds a hazard: formal academic Turkish legitimately uses the passive, `-maktadır` and fixed connectors. Stripping them produces informal text that a journal or an institution will reject. The rules below separate the two cases.

## Choose the register first

| Register | Examples | Governs |
| --- | --- | --- |
| Academic | makale, özet, bildiri, tez, hakem yanıtı, proje önerisi | Passive and `-maktadır` stay. Roadmap sentences in the introduction stay. Heading case follows the venue. |
| Official | resmî yazı, dilekçe, kurum içi yazışma | Fixed formulae stay (`Bilgilerinize arz ederim`, `Gereğini rica ederim`, `Konu:`, `İlgi:`). Letter framing is a genre element. |
| General | e-posta, rapor, blog, sohbet yanıtı | Plain active sentences; no letter framing outside letters. |

A document keeps one register. An abrupt shift inside a text is itself a sign.

## When writing

Apply the rules from the first sentence; retrofitting produces stiff text. Before handing over a draft longer than about 150 words, or any file, do the pre-send check below. When a shell is available, run the scanner first (see Scanner below). The rules cover the deliverable and the chat message that carries it.

## When editing a supplied text

1. Identify the medium (LaTeX, XeLaTeX, Markdown, plain text, email), the genre and the register. They decide which conventions apply.
2. Read the whole text before changing anything. Many problems span sentences: an evaluation with nothing behind it, a recap paragraph that repeats the section, a connector at the head of every sentence.
3. Save pasted text to a file and run `python3 scripts/scan_tr.py FILE`, with the script path taken from this skill's base directory. Without a shell, search by hand with the stems in `references/lexicon-tr.md`, folding case with `İ→i`, `I→ı`. Treat strong hits and tier A as near-certain, weak hits and tier B as candidates, tier C as a density to report.
4. Rewrite at the level of the function. Delete an unsupported evaluation or replace it with the fact it gestures at, and rebuild templated sentences. Keep the author's terminology, equations, citations, labels and claims.
5. Never invent support. Where a claim needs a number or a source that the text lacks, keep the claim, mark it `[kaynak gerekli]` or `[sayı gerekli]`, and list it under open items. An invented figure is worse than the vague original.
6. Bilingual abstracts: edit Özet and Abstract in parallel, and keep every claim, number and keyword aligned between them. Do not let one language keep a frame the other lost.
7. Return the text in its original format (a .tex file comes back as .tex), then a short change log grouped by rule family, then the open items. The change log follows the same rules.

## The rules

Each rule has Turkish candidates in `references/lexicon-tr.md` under the section of the same name.

### Claims

Every evaluative word needs the fact that justifies it in the same sentence or the one before. Without that fact, the word goes.

1. Attach no significance or symbolism to a fact. `Rotasyon, Kerr ufku yapısında kritik bir rol oynamaktadır` becomes `a > M için (G = c = 1) Kerr metriği ufuk içermez`.
2. Use no promotional adjectives (`eşsiz`, `büyüleyici`, `benzersiz`). Give a property a reader can check.
3. Do not pad with coverage claims (`geniş kabul görmüştür`). Give one dated instance with its source.
4. Do not comment on the text's own importance (`belirtmekte fayda vardır`, `unutulmamalıdır ki`).
5. Name the authority. `Araştırmalar göstermektedir` and `uzmanlar belirtmektedir` get a named source with year, or are cut.
6. End without a formula (`Tüm bu zorluklara rağmen …`, `geleceğe umutla bakılmaktadır`). The text stops after its last claim.

### Rhetorical verbs and converb tails

7. Give rhetorical verbs human subjects only. A person can emphasize (`Yazar … vurgular`); a result shows or implies, and then the sentence names the quantity. Candidates: `vurgulamaktadır`, `altını çizmektedir`, `ışık tutmaktadır`, `dikkat çekmektedir`, `ortaya koymaktadır`, `gözler önüne sermektedir`.
8. End no sentence with a converb clause that interprets it (`… göstererek literatüre katkı sağlamaktadır`). A real inference becomes its own sentence with its support. A converb that states a mechanical consequence can stay. Limit a sentence to one converb.

### Sentence templates

9. No negative parallelism: `sadece/yalnızca X değil, aynı zamanda Y`, `Bu bir X değil, bir Y`. Assert Y. A contrast stays only when a named party holds X.
10. No reflexive triads. A series has the count its content has.
11. Use `X'ten Y'ye` only for the endpoints of a real scale.
12. Open with the first claim. No `Gelin … inceleyelim`, `Hadi … bakalım`, `İşte … hakkında bilmeniz gerekenler`. A roadmap sentence in a paper introduction is a genre element and stays.
13. Close on content. No `Sonuç olarak`, `Özetle` or `Kısacası` paragraph that repeats the section. A paper's Sonuç bölümü stays, and its sentences carry content.
14. Rebuild the sentence instead of swapping a word or a punctuation mark.
15. Do not open consecutive sentences with connectors (`Ayrıca`, `Bu bağlamda`, `Buna ek olarak`). Keep a connector that marks a real logical step.

### Register

16. No assistant pleasantries or offers: `Elbette!`, `Harika bir soru`, `Kesinlikle haklısınız`, `Umarım yardımcı olmuştur`, `İster misiniz`. Write a next step as a recommendation.
17. No praise of the question or the idea. Agreement and disagreement each come with their reason.
18. No cutoff or source-gap boilerplate (`bilgim … tarihine kadar`, `mevcut bilgilere göre`). Name the unknown fact once, with where it was sought.
19. No self-reference (`Yapay zekâ dil modeli olarak`) in a deliverable. A policy limit gets one plain sentence.
20. No unfilled templates: `[Adınız]`, `[Tarih]`, `XX.XX.2026`. Fill each slot or list it as an open question.
21. No letter framing outside letters.
22. Keep formal genres formal. Humor or deliberate roughness in a paper, proposal, hakem yanıtı or official letter trades one tell for a register error.

### Formatting and typography

23. No bold in running text, except a term at its definition.
24. No inline-header lists (`- **Terim:** açıklama`, `\item \textbf{Terim:}`). Use a table or numbered sentences.
25. No emoji.
26. No em dash in prose; use a comma, colon, parentheses or a new sentence. Exempt: eponyms (`Kerr–Taub–NUT`), ranges, dialogue dashes. In LaTeX, `---` does not appear.
27. Quotation marks: typeset text takes `“ ”` and `‘ ’`; plain text takes straight quotes. In XeLaTeX use `\enquote{}` from csquotes or typed `“ ”`, never straight `"`. One style per document.
28. Heading case follows the venue: many DergiPark journals use the APA 7 Turkish adaptation (each word of level 1 to 3 headings capitalized), others use sentence case. Without a venue, sentence case. Never mix.
29. Keep the document's decimal mark (`0,3` in running Turkish text; inside math mode the source stays untouched).
30. Markup belongs to its medium: no Markdown in LaTeX source or in email.

### Sources and citations

31. Resolve every identifier (DOI, DergiPark link, TR Dizin record, ISBN) before citing. A reference recalled from memory and not yet checked is labeled unverified.
32. A citation supports its own sentence. Remove tangential references and bibliography entries the text never cites.
33. Strip tool residue (`turn0search0`, `oaicite`, `[web:1]`, orphan `[^1]`) and tracking parameters (`utm_`, `fbclid`, `gclid`, `wprov`).
34. Check APA 7 form for Turkish references: Turkish titles stay in Turkish, and `&` becomes `ve` in Turkish-language text.
35. Link to the item itself (DOI, arXiv abstract), never to a homepage.

## Conventions that look like signs and stay

1. Passive and impersonal forms (`incelenmiştir`, `elde edilmiştir`). Do not rewrite into first person.
2. `-maktadır` as formal register. Report the rate per 100 sentences, and act only when nearly every sentence carries it.
3. Official formulae (`Bilgilerinize arz ederim`, `Saygılarımla`, `Konu:`, `İlgi:`).
4. Roadmap sentences in an introduction.
5. En dashes in eponyms and ranges; the serial comma where house style uses it.
6. Technical senses: `kritik sıcaklık`, `temel durum`, `enerji manzarası`, `etkileşim` (physical coupling), `derinlemesine görüşme`, `paradigma` in the philosophy of science.
7. Hedges that encode real uncertainty, stated once and specifically.
8. Heading case the venue requires.

If `humaner` is also installed, `humanertr` governs the Turkish passages of a mixed document and `humaner` governs the English ones. If the older `humanizer` skill is installed, prefer this skill: it removes hyphens from compound modifiers, rewrites passive voice and adds first-person opinion, all of which damage formal Turkish.

## Scanner

`scripts/scan_tr.py` (Python 3, standard library only) reports surface markers with line and column. It folds case with the Turkish pairs (`İ→i`, `I→ı`), matches stems with suffix tails, and blanks out code, math, URLs, comments, verbatim environments, macro definitions and LaTeX reference commands before matching.

```
python3 scripts/scan_tr.py makale.tex
python3 scripts/scan_tr.py --min-severity strong rapor.md
python3 scripts/scan_tr.py --json yazi.txt
python3 scripts/scan_tr.py --format md -     # read standard input
python3 scripts/scan_tr.py --list-rules
```

| Severity | Meaning |
| --- | --- |
| `strong` | near-certain tell; rebuild the sentence |
| `weak` | candidate; judge it in context, since technical senses and human subjects are exempt |
| `check` | prompt for a manual check: connector density, `-maktadır` density, converb chains, letter framing, heading style, decimal mark |

The exit status is 1 when any strong hit remains. The input must be UTF-8 Turkish with proper letters; ASCII-typed Turkish is not recognized. The candidate lists are extrapolations and the thresholds are uncalibrated (`references/sources.md`), so a weak hit is a prompt to read the sentence, not a verdict. A clean scan does not certify the prose.

## Pre-send check

Fix a hit by rebuilding the sentence; a word swap leaves the pattern in place.

1. Search for `—` and for the tier A stems in the lexicon.
2. Search for `sadece`, `yalnızca` and `salt` followed within 80 characters by `değil`.
3. Read every sentence that ends in an `-erek/-arak` clause and delete the clause if it interprets.
4. Count bold spans and list items that open with a bold label. Expect zero.
5. Compare each group of three with the count the content has.
6. Read the first and last sentences. The first makes a claim; the last carries content, with no recap and no offer.
7. Check each evaluative word for the fact beside it.
8. Count sentence-initial connectors and `-maktadır` per 100 sentences; a clustered run is a sign, a steady formal rate is the register.
9. Resolve every reference and URL, then strip tracking parameters and tool residue.
10. Check heading case, quote style and decimal mark against the target venue and medium.
11. In a bilingual abstract, check that Özet and Abstract make the same claims with the same numbers.

A clean pass does not certify the prose: unsupported claims written in plain words still need a reading.
