#!/usr/bin/env python3
"""Scan prose for surface signs of AI-generated writing.

Usage:
  python3 scan.py [options] FILE [FILE ...]
  python3 scan.py --list-rules

Options:
  --format auto|md|tex|txt   input format (default: from the file extension)
  --lang auto|en|tr          rule set (default: Turkish rules added when
                             Turkish letters are frequent)
  --min-severity LEVEL       strong, weak or check (default: check, i.e. all)
  --max-per-rule N           hits listed per rule in text output (default 25)
  --json                     machine-readable output

Pass "-" as FILE to read standard input, together with --format.

Before matching, the scanner blanks out code, math, URLs, HTML comments,
YAML front matter, LaTeX comments, verbatim environments, macro definitions
and LaTeX reference commands, so hits fall on prose. Severities:
  strong  near-certain tell: rebuild the sentence
  weak    candidate: judge it in context (technical senses are exempt)
  check   prompt for the manual check (triads, heading case, quote style)

Exit status: 0 when no strong hit remains, 1 when at least one does,
2 on errors. The scanner sees surface markers only. Unsupported claims that
use no flagged word, recap paragraphs and synonym swaps need a reading.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

STRONG, WEAK, CHECK = "strong", "weak", "check"
RANK = {STRONG: 0, WEAK: 1, CHECK: 2}
ALL_FORMATS = frozenset({"md", "tex", "txt"})
I, M, S = re.IGNORECASE, re.MULTILINE, re.DOTALL

URL_RE = re.compile(r"https?://[^\s<>\"'`)\]}]+")
TRACKING_RE = re.compile(
    r"[?&](utm_[a-z]+|wprov|fbclid|gclid|mc_cid|mc_eid|igshid)=([^&#\s]*)", I
)


# --------------------------------------------------------------------------
# Masking. Every mask keeps string length and newlines, so offsets in the
# masked views equal offsets in the original text.
# --------------------------------------------------------------------------

def blank(s: str) -> str:
    return re.sub(r"[^\n]", " ", s)


def mask(text: str, pattern: "re.Pattern[str]") -> str:
    return pattern.sub(lambda m: blank(m.group(0)), text)


FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


def mask_fences(text: str) -> str:
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        if fence is None:
            m = FENCE_RE.match(line)
            if m:
                fence = m.group(1)
                out.append(blank(line))
            else:
                out.append(line)
        else:
            stripped = line.strip()
            if stripped.startswith(fence) and set(stripped) <= {fence[0]}:
                fence = None
            out.append(blank(line))
    return "".join(out)


MD_MASKS = [
    re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", S),  # YAML front matter
    re.compile(r"<!--.*?-->", S),  # HTML comments
    re.compile(r"(`{1,3})(?!`).*?(?<!`)\1(?!`)"),  # inline code
    re.compile(r"\$\$.*?\$\$", S),  # display math
    re.compile(r"\\\[.*?\\\]", S),
    re.compile(r"\\\(.*?\\\)", S),
    re.compile(r"(?<![\\$\w])\$(?=[^\s$])[^$\n]*?(?<=[^\s\\])\$(?![\w$])"),  # inline math
    re.compile(r"^[ \t]*\[[^\]\n]+\]:[ \t]*\S.*$", M),  # link and footnote definitions
    re.compile(r"\]\([^)\n]*\)"),  # link targets
    re.compile(r"<https?://[^>\s]+>"),  # autolinks
    URL_RE,
]

TEX_BASE_MASKS = [
    re.compile(r"(?<!\\)%.*$", M),  # comments
    re.compile(
        r"\\begin\{(verbatim\*?|Verbatim|lstlisting|minted|comment|alltt)\}.*?\\end\{\1\}", S
    ),
    re.compile(
        r"\\begin\{(equation|align|alignat|eqnarray|multline|gather|flalign|displaymath"
        r"|math|dmath|subequations)(\*?)\}.*?\\end\{\1\2\}",
        S,
    ),
    re.compile(r"\$\$.*?\$\$", S),
    re.compile(r"\\\[.*?\\\]", S),
    re.compile(r"\\\(.*?\\\)", S),
    re.compile(r"(?<!\\)\$(?:[^$\\]|\\.)+?(?<!\\)\$", S),  # inline math
    re.compile(
        r"^[ \t]*\\(?:(?:re)?newcommand|providecommand|def|let|DeclareMathOperator"
        r"|(?:re)?newenvironment|newtheorem|setcounter|setlength)\b.*$",
        M,
    ),
    re.compile(
        r"\\(?:cite[a-zA-Z]*|nocite|ref|eqref|autoref|[cC]ref|pageref|label|input|include"
        r"|includegraphics|bibliography|bibliographystyle|usepackage|RequirePackage"
        r"|documentclass|hypersetup|graphicspath|url|href|SI|si|unit|qty|num)\*?"
        r"(?:\[[^\]]*\])*\{[^{}]*\}"
    ),
    URL_RE,
]

TEX_PROSE_MASKS = [
    re.compile(r"\\(?:begin|end)\{[^}]*\}(?:\[[^\]]*\])?(?:\{[^}]*\})?"),
    re.compile(r"\\[A-Za-z@]+\*?"),
]


def masked_views(text: str, fmt: str) -> tuple[str, str]:
    """Return (base, prose). For LaTeX, base keeps command names so
    structural rules can see \\textbf, \\item and \\section; prose blanks
    them. For Markdown and plain text the two views are the same."""
    if fmt == "tex":
        base = text
        for p in TEX_BASE_MASKS:
            base = mask(base, p)
        prose = base
        for p in TEX_PROSE_MASKS:
            prose = mask(prose, p)
        return base, prose
    prose = mask_fences(text)
    for p in MD_MASKS:
        prose = mask(prose, p)
    return prose, prose


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

@dataclass
class Ctx:
    text: str
    base: str
    prose: str
    fmt: str
    lang: str

    @property
    def view(self) -> str:
        return self.base if self.fmt == "tex" else self.prose


Judge = Callable[[Ctx, "re.Match[str]", str], Optional[str]]


@dataclass
class Rule:
    id: str
    severity: str
    category: str
    pattern: "re.Pattern[str]"
    hint: str
    formats: frozenset = ALL_FORMATS
    lang: Optional[str] = None
    judge: Optional[Judge] = None
    on: str = "prose"


def rule(id, severity, category, pattern, hint, flags=I, formats=ALL_FORMATS,
         lang=None, judge=None, on="prose") -> Rule:
    return Rule(id, severity, category, re.compile(pattern, flags), hint,
                frozenset(formats), lang, judge, on)


LIST_PREFIX = re.compile(
    r"[ \t]*(?:[-*+]|\d+[.)]|#{1,6}|\\item(?:\[[^\]]*\])?)[ \t]*[\"'\u201C\u2018(\[]*"
)


def sentence_initial(text: str, pos: int) -> bool:
    i = pos - 1
    while i >= 0 and text[i] in " \t\"'\u201C\u2018([{~":
        i -= 1
    if i < 0:
        return True
    if text[i] == "\n":
        j = i - 1
        while j >= 0 and text[j] in " \t":
            j -= 1
        if j < 0 or text[j] == "\n":
            return True  # paragraph start
        return text[j] in ".!?"
    line_start = text.rfind("\n", 0, pos) + 1
    if LIST_PREFIX.fullmatch(text[line_start:pos]):
        return True
    return text[i] in ".!?"


def initial_strong_else_weak(ctx: Ctx, m, sev):
    return STRONG if sentence_initial(ctx.view, m.start()) else WEAK


def initial_only(ctx: Ctx, m, sev):
    return sev if sentence_initial(ctx.view, m.start()) else None


def skip_surname(ctx: Ctx, m, sev):
    # "Foster's reactance theorem", "Garner (2019)", "as Foster showed"
    if not m.group(0)[0].isupper():
        return sev
    after = ctx.text[m.end():m.end() + 12]
    if re.match(r"(?:'|’)s\b|\s+et\s+al|\s*\(\d{4}|\s*\\cite|\s*\[\d", after):
        return None
    if not sentence_initial(ctx.view, m.start()):
        return None
    return sev


LITERAL_ALIGN = re.compile(
    r"\b(?:axis|axes|field|fields|direction|orbital|spins?|magnetic|beams?|lattice"
    r"|polari[sz]ation|grains?|crystal|moments?|dipoles?|fibres?|fibers?|z-axis)\b",
    I,
)


def align_judge(ctx: Ctx, m, sev):
    before = ctx.prose[max(0, m.start() - 25):m.start()]
    after = ctx.prose[m.end():m.end() + 40]
    if LITERAL_ALIGN.search(before) or LITERAL_ALIGN.search(after):
        return None  # spins aligned with the rotation axis
    return sev


def skip_scripture(ctx: Ctx, m, sev):
    before = ctx.prose[max(0, m.start() - 5):m.start()]
    if m.group(0)[0].isupper() and re.search(r"(?:Old|New)\s+$", before):
        return None
    return sev


LANDSCAPE_OK_BEFORE = re.compile(
    r"(?:energy|potential|string|fitness|loss|vacuum|optimi[sz]ation|band|moduli)"
    r"[\s-]+$",
    I,
)


def landscape_judge(ctx: Ctx, m, sev):
    before = ctx.prose[max(0, m.start() - 30):m.start()]
    after = ctx.prose[m.end():m.end() + 20]
    if LANDSCAPE_OK_BEFORE.search(before):
        return None
    if re.match(r"\s+(?:orientation|mode|page|format)\b", after, I):
        return None
    return sev


CITATION_RE = re.compile(
    r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{"
    r"|\[\d+(?:\s*[,\u2013-]\s*\d+)*\]"
    r"|\[@"
    r"|\([A-Z][A-Za-z'\u2019-]+(?:\s+(?:et al\.|and|&)\s*[A-Za-z'\u2019-]*)?,?\s+\d{4}[a-z]?\)"
    r"|\[\^"
)


def needs_citation(ctx: Ctx, m, sev):
    window = ctx.text[m.start():m.end() + 120]
    return None if CITATION_RE.search(window) else sev


def weak_in_txt(ctx: Ctx, m, sev):
    return WEAK if ctx.fmt == "txt" else sev


def closer_judge(ctx: Ctx, m, sev):
    if not sentence_initial(ctx.view, m.start()):
        return None
    return WEAK if ctx.fmt == "tex" else sev


def underscore_line_judge(ctx: Ctx, m, sev):
    start = ctx.prose.rfind("\n", 0, m.start()) + 1
    end = ctx.prose.find("\n", m.end())
    line = ctx.prose[start:end if end != -1 else len(ctx.prose)]
    return None if re.fullmatch(r"[\s_]*", line) else sev


def triad_judge(ctx: Ctx, m, sev):
    words = [m.group(1), m.group(2), m.group(3)]
    if all(w[0].isupper() for w in words):
        return None  # proper names
    if ctx.prose[max(0, m.start() - 2):m.start()] == ", ":
        return None  # part of a longer list
    return sev


DELETE_OR_SAY = "Delete it, or say what fails without it."
SHOW_OR_STATE = "Use 'show' or 'state' with the quantity, or delete it."
STATE_CHANGE = "State what changes, with the quantity."
CHECKABLE = "Replace it with a property a reader can check."
NAME_SOURCE = "Name the source with a citation, or cut the claim."
REBUILD = "Rebuild the sentence around the claim itself."

STRONG_TAILS = (
    "highlighting|underscoring|emphasi[sz]ing|symboli[sz]ing|showcasing|fostering"
    "|cultivating|solidifying|cementing|underlining|paving the way"
)
WEAK_TAILS = (
    "reflecting|encompassing|ensuring|contributing to|reinforcing|signall?ing|marking"
    "|demonstrating|illustrating|indicating|suggesting|setting the stage|offering|providing"
)
EMPHASIS_TARGETS = (
    r"insights?|contributions?|information|resources?|tools?|perspectives?|lessons?|addition"
)
KEY_STRONG = r"role|roles|takeaways?|insights?|turning\s+point|moment|players?|drivers?|pillars?"
KEY_WEAK = (
    r"factors?|aspects?|components?|elements?|features?|points?|challenges?|areas?|steps?"
    r"|questions?|findings?|results?|contributions?|ingredients?|ideas?|issues?"
    r"|considerations?|themes?|concepts?|differences?|advantages?|benefits?|lessons?"
    r"|implications?|mechanisms?"
)
ROLE_ADJ = (
    r"crucial|key|vital|pivotal|significant|important|central|major|critical|essential"
    r"|fundamental|instrumental|decisive|prominent|integral"
)

RULES: list[Rule] = [
    # ---- dashes
    rule("em-dash", STRONG, "dash", "\u2014",
         "Em dash in prose: use a comma, colon, parentheses or a new sentence, and "
         "rebuild the sentence."),
    rule("tex-em-dash", STRONG, "dash", r"(?<!-)---(?!-)",
         "LaTeX em dash: rebuild the sentence without it.", formats={"tex"}),
    rule("double-hyphen-dash", STRONG, "dash", r"(?<=\S) -- (?=\S)",
         "Spaced double hyphen used as a dash: rebuild the sentence.",
         formats={"md", "txt"}),
    rule("tex-spaced-en-dash", WEAK, "dash", r"(?<=\S) -- (?=\S)",
         "Spaced en dash used as a parenthetical dash: it does the em dash's job.",
         formats={"tex"}),
    rule("spaced-en-dash", WEAK, "dash", "(?<=\\S) \u2013 (?=\\S)",
         "Spaced en dash used as a parenthetical dash: it does the em dash's job."),

    # ---- vocabulary
    rule("additionally", WEAK, "vocabulary", r"\badditionally\b",
         "Delete it, or use 'also' inside the sentence.", judge=initial_strong_else_weak),
    rule("align-with", WEAK, "vocabulary", r"\balign(?:s|ed|ing)?\s+with\b",
         "Use 'agree with' or 'match'. Literal alignment (axes, spins, fields, beams) "
         "is fine.", judge=align_judge),
    rule("boast", STRONG, "vocabulary", r"\bboast(?:s|ed|ing)?\b", "Use 'has'."),
    rule("bolster", WEAK, "vocabulary", r"\bbolster(?:s|ed|ing)?\b", "Name the mechanism."),
    rule("crucial", STRONG, "vocabulary", r"\bcrucial(?:ly)?\b", DELETE_OR_SAY),
    rule("pivotal", STRONG, "vocabulary", r"\bpivotal\b", DELETE_OR_SAY),
    rule("vital", WEAK, "vocabulary", r"\bvital\b", DELETE_OR_SAY),
    rule("delve", STRONG, "vocabulary", r"\bdelv(?:e|es|ed|ing)\b",
         "Examine the thing without announcing it."),
    rule("emphasize", WEAK, "vocabulary", r"\bemphasi[sz](?:e|es|ed|ing)\b",
         "A person can emphasize; a result shows or implies. Check the subject."),
    rule("enduring", WEAK, "vocabulary", r"\benduring\b", "Give the duration."),
    rule("enhance", WEAK, "vocabulary", r"\benhanc(?:e|es|ed|ing)\b",
         "Use 'increase' or 'improve' with the amount. A measured enhancement is fine."),
    rule("essential", WEAK, "vocabulary",
         r"\bessential\b(?!\s+(?:singularit|spectr|supremum|range|boundary|self-adjoint|image))",
         DELETE_OR_SAY + " Technical senses (essential singularity) are fine."),
    rule("foster", STRONG, "vocabulary", r"\bfoster(?:s|ed|ing)?\b",
         "Use the causal verb that applies.", judge=skip_surname),
    rule("garner", STRONG, "vocabulary", r"\bgarner(?:s|ed|ing)?\b",
         "Use 'get' or 'receive'.", judge=skip_surname),
    rule("highlight", STRONG, "vocabulary", r"\bhighlight(?:s|ed|ing)?\b", SHOW_OR_STATE),
    rule("underscore", STRONG, "vocabulary", r"\bunderscor(?:e|es|ed|ing)\b", SHOW_OR_STATE),
    rule("showcase", STRONG, "vocabulary", r"\bshowcas(?:e|es|ed|ing)\b", SHOW_OR_STATE),
    rule("interplay", STRONG, "vocabulary", r"\binterplay\b",
         "State the actual relation (coupling, dependence)."),
    rule("intricate", STRONG, "vocabulary", r"\bintricat(?:e|ely)\b|\bintricac(?:y|ies)\b",
         "Name the complication."),
    rule("key-strong", STRONG, "vocabulary", rf"\bkey\s+(?:{KEY_STRONG})\b", DELETE_OR_SAY),
    rule("key-weak", WEAK, "vocabulary",
         rf"\bkey\s+(?:{KEY_WEAK})\b|\b(?:is|are|was|were|remains?)\s+key\b", DELETE_OR_SAY),
    rule("landscape", WEAK, "vocabulary", r"\blandscapes?\b",
         "Use 'field' or 'literature'. Energy, potential, string and loss landscapes are "
         "fine.", judge=landscape_judge),
    rule("tapestry", STRONG, "vocabulary", r"\btapestr(?:y|ies)\b",
         "Delete it and state the evidence."),
    rule("testament", STRONG, "vocabulary", r"\btestament\b",
         "Delete it and state the evidence.", judge=skip_scripture),
    rule("valuable-strong", STRONG, "vocabulary", rf"\bvaluable\s+(?:{EMPHASIS_TARGETS})\b",
         "State the insight itself."),
    rule("valuable", WEAK, "vocabulary", rf"\bvaluable\b(?!\s+(?:{EMPHASIS_TARGETS})\b)",
         "State what the value is."),
    rule("vibrant", STRONG, "vocabulary", r"\bvibrant\b", CHECKABLE),
    rule("encompass", WEAK, "vocabulary", r"\bencompass(?:es|ed|ing)?\b",
         "Use 'include' or 'cover'."),

    # ---- significance and legacy
    rule("plays-a-role", STRONG, "significance",
         rf"\b(?:play|plays|played|playing|serve|serves|served|serving)\s+(?:an?\s+)?"
         rf"(?:\w+\s+){{0,2}}?(?:{ROLE_ADJ})\s+role\b", STATE_CHANGE),
    rule("stands-as", STRONG, "significance", r"\bstand(?:s|ing)?\s+as\b",
         "Use 'is', or delete the frame."),
    rule("serves-as", WEAK, "copula",
         r"\b(?:serve|serves|served|serving|functions|functioned)\s+as\b",
         "Use 'is' unless the relation is literal."),
    rule("reminder", STRONG, "significance", r"\bserv(?:e|es|ed|ing)\s+as\s+a\s+reminder\b",
         "Delete the frame and state the fact."),
    rule("marks-shift", STRONG, "significance",
         r"\bmark(?:s|ed|ing)?\s+(?:a|an|the)\s+(?:\w+\s+){0,2}?(?:turning\s+point|shift"
         r"|milestone|watershed|new\s+era|departure|step\s+forward|paradigm\s+shift)\b",
         "State the change itself."),
    rule("broader", STRONG, "significance",
         r"\breflect(?:s|ed|ing)?\s+(?:a\s+|the\s+)?broader\b|\bbroader\s+(?:trends?"
         r"|movements?|shifts?)\b", "Delete it, or cite the trend with data."),
    rule("sets-the-stage", STRONG, "significance", r"\bset(?:s|ting)?\s+the\s+stage\s+for\b",
         "Say what follows and why."),
    rule("paves-the-way", WEAK, "significance", r"\bpav(?:e|es|ed|ing)\s+the\s+way\b",
         "Say what follows and why."),
    rule("indelible", STRONG, "significance", r"\bindelible\s+mark\b", STATE_CHANGE),
    rule("cornerstone", STRONG, "significance", r"\bcornerstones?\s+of\b|\bunique\s+window\b",
         "Delete the frame and state the fact."),
    rule("deeply-rooted", WEAK, "significance", r"\bdeeply\s+rooted\b", "Give the history."),
    rule("legacy", STRONG, "significance", r"\b(?:enduring|lasting)\s+legacy\b", STATE_CHANGE),
    rule("evolving", STRONG, "significance",
         r"\b(?:ever-|rapidly\s+|constantly\s+)evolving\b|\bevolving\s+landscape\b",
         "Name the change and its date."),
    rule("profound-strong", STRONG, "significance",
         r"\bprofound\s+(?:implications?|impact|significance|influence|consequences?)\b",
         "State the consequence."),
    rule("profound", WEAK, "significance", r"\bprofound(?:ly)?\b", "State the consequence."),

    # ---- promotion and coverage
    rule("promotional", STRONG, "promotion",
         r"\b(?:renowned|groundbreaking|breathtaking|stunning|nestled|must-visit)\b"
         r"|\bin\s+the\s+heart\s+of\b", CHECKABLE),
    rule("promotional-weak", WEAK, "promotion",
         r"\b(?:cutting-edge|world-class|commitment\s+to)\b", CHECKABLE),
    rule("rich-figurative", STRONG, "promotion",
         r"\brich\s+(?:history|heritage|tapestry|tradition|cultural|culture|legacy|array)\b",
         CHECKABLE),
    rule("rich-structure", WEAK, "promotion",
         r"\brich\s+(?:structure|phenomenology|physics|dynamics|behaviou?r)\b",
         "Say what the structure contains."),
    rule("coverage", STRONG, "coverage",
         r"\bindependent\s+coverage\b|\bsocial\s+media\s+presence\b",
         "Give one dated instance with its source, or cut it."),
    rule("coverage-weak", WEAK, "coverage", r"\bfeatured\s+in\b|\bwidely\s+cited\b",
         "Give one dated instance with its source, or cut it."),

    # ---- participle tails
    rule("participle-tail", STRONG, "participle",
         rf",\s+(?:thereby\s+|thus\s+)?(?:{STRONG_TAILS})\b",
         "Interpretive -ing tail: delete it, or make the inference its own sentence "
         "with support."),
    rule("participle-tail-weak", WEAK, "participle",
         rf",\s+(?:thereby\s+|thus\s+)?(?:{WEAK_TAILS})\b",
         "Check whether this -ing tail interprets the sentence; keep it only if it "
         "states a consequence."),

    # ---- attribution
    rule("vague-attribution", STRONG, "attribution",
         r"\b(?:experts|observers|critics|scholars|analysts|commentators|researchers)\s+"
         r"(?:argue|believe|say|note|suggest|contend|agree|have\s+(?:noted|cited|argued"
         r"|suggested))\b|\bsome\s+critics\b|\bindustry\s+reports\b",
         NAME_SOURCE, judge=needs_citation),
    rule("studies-show", STRONG, "attribution",
         r"\b(?:studies|research|reports|surveys)\s+(?:show|shows|suggest|suggests"
         r"|have\s+shown|indicate|indicates)\b", NAME_SOURCE, judge=needs_citation),
    rule("several-sources", WEAK, "attribution",
         r"\bseveral\s+(?:sources|publications|studies)\b",
         "Check that several are cited."),

    # ---- editorializing
    rule("important-to-note", STRONG, "editorializing",
         r"\bit\s+is\s+(?:important|worth|crucial|essential|interesting|noteworthy)\s+"
         r"(?:to\s+(?:note|mention|emphasi[sz]e|highlight|remember|consider|recogni[sz]e"
         r"|understand|point\s+out)|noting|mentioning|emphasi[sz]ing|highlighting)\b"
         r"|\bworth\s+noting\b",
         "Delete the frame and state the point; placement carries emphasis."),
    rule("should-be-noted", WEAK, "editorializing",
         r"\bit\s+should\s+be\s+(?:noted|emphasi[sz]ed|stressed|highlighted|pointed\s+out)\b",
         "Delete the frame and state the point."),
    rule("notably", STRONG, "editorializing", r"\b(?:Notably|Importantly|Crucially)\b",
         "Delete the adverb; placement carries emphasis.", flags=0, judge=initial_only),
    rule("notably-weak", WEAK, "editorializing",
         r"\b(?:Interestingly|Remarkably|Significantly)\b,",
         "Delete the adverb unless the surprise is the point.", flags=0, judge=initial_only),

    # ---- sentence templates
    rule("not-only", STRONG, "template", r"\bnot\s+only\b[^.;!?\n]{0,120}?\bbut(?:\s+also)?\b",
         "Negative parallelism: assert the second part."),
    rule("not-just-its", STRONG, "template",
         r"\b(?:it'?s|it\s+is|this\s+is|that'?s|that\s+is|is|are|was|were)\s+not\s+"
         r"(?:just|only|merely|simply)\b[^.;!?\n]{0,80}?[,;:\u2014\u2013-]\s*"
         r"(?:it'?s|it\s+is|this\s+is|they'?re|they\s+are|but)\b",
         "Negative parallelism: assert the second part."),
    rule("its-not-x-its-y", STRONG, "template",
         r"\b(?:it'?s|it\s+is|this\s+is|that'?s)\s+not\s+[^.!?\n]{1,60}[.!?]\s+"
         r"(?:it'?s|it\s+is|this\s+is|that'?s)\s",
         "Negative parallelism across sentences: assert the second part."),
    rule("not-just", WEAK, "template",
         r"\bnot\s+(?:just|merely)\b|\bisn'?t\s+(?:just|only|merely|simply)\b",
         "Possible negative parallelism: check for a contrast with a view nobody stated."),
    rule("no-x-no-y-just", STRONG, "template",
         r"\bno\s+[^,.;\n]{1,25},\s+no\s+[^,.;\n]{1,25}(?:,\s+(?:and\s+)?no\s+[^,.;\n]{1,25})*"
         r"[,.;:\u2014\u2013-]?\s+just\b",
         "Template 'no X, no Y, just Z': state Z."),
    rule("challenges-formula", STRONG, "closer",
         r"\bDespite\s+(?:its|their|these|this|the)\b[^.;!?\n]{0,80}?\b(?:challenges|limitations"
         r"|setbacks|obstacles|hurdles)\b|\bcontinues?\s+to\s+thrive\b"
         r"|\bfuture\s+(?:looks|is)\s+bright\b|\bexciting\s+times\b",
         "Formulaic challenges-and-prospects ending: delete it; stop after the last claim."),
    rule("future-outlook", WEAK, "closer", r"\bfuture\s+(?:outlook|prospects)\b",
         "Check for a formulaic prospects paragraph."),
    rule("false-range", STRONG, "template",
         r"\bfrom\s+[^,.;:\n]{1,40}?\s+to\s+[^,.;:\n]{1,40}?,\s+(?:and\s+)?from\s+"
         r"[^,.;:\n]{1,40}?\s+to\b",
         "Repeated 'from X to Y': list the items or name the category."),
    rule("triad", CHECK, "triad",
         r"\b([^\W\d_]{3,}(?:-[^\W\d_]+)?),\s+([^\W\d_]{3,}(?:-[^\W\d_]+)?),?\s+"
         r"(?:and|or|ve|veya)\s+([^\W\d_]{3,}(?:-[^\W\d_]+)?)\b",
         "Group of three: keep it only if the content has exactly three items.",
         judge=triad_judge),

    # ---- openers and closers
    rule("closer", STRONG, "closer",
         r"\b(?:In\s+summary|In\s+conclusion|To\s+summari[sz]e|To\s+sum\s+up|Overall"
         r"|Ultimately|Taken\s+together|In\s+essence|All\s+in\s+all|In\s+short)\b",
         "Recap opener: end on the last claim instead.", flags=0, judge=closer_judge),
    rule("here-is", STRONG, "opener",
         r"\bHere(?:'s|\u2019s|\s+is|\s+are)\s+(?:a|an|the|your|some)\b",
         "Announcement: start with the first claim.", flags=0, judge=initial_only),
    rule("lets-explore", STRONG, "opener",
         r"\bLet(?:'s|\u2019s|\s+us)\s+(?:dive|delve|explore|unpack|break\s+(?:this|it|that)"
         r"\s+down|take\s+a\s+(?:closer|deeper)\s+look|walk\s+through)\b",
         "Announcement: start with the first claim."),
    rule("dive-into", WEAK, "opener", r"\bdeep\s+dive\b|\bdive\s+(?:into|deeper)\b",
         "Examine the thing without announcing it."),

    # ---- chat residue
    rule("chat-offer", STRONG, "chat",
         r"\bLet\s+me\s+know\s+if\b|\bFeel\s+free\s+to\b|\bWould\s+you\s+like\s+(?:me\s+to"
         r"|a|an|more)\b|\bIs\s+there\s+anything\s+else\b",
         "Assistant offer: state the next step as a recommendation, or cut it.",
         judge=weak_in_txt),
    rule("chat-pleasantry", STRONG, "chat",
         r"\bI\s+hope\s+(?:this|that|it)\s+helps\b|\b(?:Great|Excellent|Good)\s+question\b"
         r"|\bYou(?:'re|\u2019re|\s+are)\s+(?:absolutely|completely|totally)\s+right\b"
         r"|^[ \t]*(?:Certainly|Of\s+course|Absolutely|Sure)!",
         "Assistant pleasantry: delete it.", flags=I | M),
    rule("ai-self-reference", STRONG, "chat",
         r"\bAs\s+an\s+AI\b|\bas\s+a\s+(?:large\s+)?language\s+model\b"
         r"|\bI\s+(?:cannot|can't|can\u2019t)\s+(?:browse|access\s+(?:the\s+internet|real-time))\b",
         "AI self-reference: delete it."),
    rule("cutoff-boilerplate", STRONG, "chat",
         r"\bAs\s+of\s+my\s+(?:last|latest)\s+(?:update|training|knowledge)\b"
         r"|\b(?:my|the)\s+(?:knowledge|training)\s+cut-?off\b"
         r"|\bwhile\s+specific\s+details\s+(?:are|remain)\s+(?:limited|scarce)\b"
         r"|\bnot\s+widely\s+(?:documented|available|disclosed|reported)\b"
         r"|\bbased\s+on\s+(?:the\s+)?available\s+information\b"
         r"|\bin\s+the\s+provided\s+(?:sources|search\s+results|context|documents?|text)\b",
         "Name the unknown fact once, with where it was sought."),

    # ---- placeholders
    rule("placeholder", STRONG, "placeholder",
         r"\[(?:Your|Insert|Enter|Add|Describe|Company|Name|Date|Title|Author|Organi[sz]ation"
         r"|Recipient|Placeholder)\b[^\]\n]{0,50}\]"
         r"|\b(?:INSERT|PASTE|ADD|REPLACE|YOUR)_[A-Z_]{2,}\b"
         r"|\b(?:19|20)\d\d-(?:xx|XX)-(?:xx|XX)\b",
         "Unfilled template slot: fill it or list it as an open question.", flags=0),
    rule("underscore-blank", STRONG, "placeholder", r"(?<![\w_])_{4,}(?![\w_])",
         "Unfilled blank: fill it or list it as an open question.", flags=0,
         judge=underscore_line_judge),

    # ---- tool residue
    rule("tool-residue", STRONG, "residue",
         r"\bturn\d+(?:search|image|news|view|file|fetch|product)\d+\b|\bciteturn\w*"
         r"|contentReference\[oaicite:\d+\]|\boaicite\b|\boai_citation\b"
         r"|\[attached_file:\d+\]|\[web:\d+\]|\bgrok_card\b|\{index=\d+\}",
         "Chatbot citation residue: delete it and cite the source properly.", flags=0),

    # ---- formatting
    rule("bold-label-list", STRONG, "format",
         r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?:\*\*|__)[^*_\n]{1,80}?(?::[ \t]*(?:\*\*|__)"
         r"|(?:\*\*|__)[ \t]*[:\u2014\u2013-])",
         "Inline-header list item: use a table or full sentences.", flags=M,
         formats={"md", "txt"}),
    rule("bold-span", WEAK, "format",
         r"(?<![*\w])\*\*(?!\s)[^*\n]+?(?<!\s)\*\*(?![*\w])"
         r"|(?<![_\w])__(?!\s)[^_\n]+?(?<!\s)__(?![_\w])",
         "Bold in running text: allowed only for a term at its definition.", flags=0,
         formats={"md"}),
    rule("md-bold-in-plain-text", WEAK, "format", r"(?<![*\w])\*\*(?!\s)[^*\n]+?(?<!\s)\*\*",
         "Markdown bold in plain text or email.", flags=0, formats={"txt"}),
    rule("tex-item-bold-label", STRONG, "format",
         r"\\item\s+(?:\\textbf\{[^}\n]{1,80}\}\s*[:.\u2014\u2013-]|\\textbf\{[^}\n]{1,80}[:.]\})",
         "Inline-header list item: use full sentences.", flags=0, formats={"tex"}, on="base"),
    rule("tex-bold", WEAK, "format", r"\\textbf\{|\{\\bf\s|\\bfseries\b",
         "Bold in running text: allowed only for a term at its definition.", flags=0,
         formats={"tex"}, on="base"),
    rule("markdown-in-tex", STRONG, "format", r"\*\*[^*\n]+\*\*|^[ \t]*#{1,6}[ \t]+\S",
         "Markdown syntax in LaTeX source.", flags=M, formats={"tex"}),
    rule("emoji", STRONG, "format",
         "[\U0001F000-\U0001FAFF\u2600-\u2608\u260A-\u27BF\u2B00-\u2BFF\uFE0F]",
         "Emoji in prose.", flags=0),
    rule("tex-straight-quotes", WEAK, "quotes", r'"',
         "Straight double quote in LaTeX: open with two grave accents, close with two "
         "apostrophes.", flags=0, formats={"tex"}),

    # ---- Turkish (heuristic calques; the source page covers English only)
    rule("tr-role", STRONG, "turkish",
         r"\b(?:önemli|kritik|kilit|hayati|merkezi|belirleyici|temel)\s+(?:bir\s+)?rol(?:ü)?"
         r"\s+oyna\w*", "Significance frame: state what changes and by how much.", lang="tr"),
    rule("tr-importance", STRONG, "turkish",
         r"\b(?:kritik|büyük|hayati|son\s+derece)\s+(?:bir\s+)?öneme?\s+(?:sahip\w*|taşı\w*)",
         "Significance frame: state the consequence.", lang="tr"),
    rule("tr-underline", STRONG, "turkish", r"\baltını\s+çiz\w*",
         "Rhetorical verb ('underscores'): use 'gösterir' with the quantity, or delete it.",
         lang="tr"),
    rule("tr-shed-light", WEAK, "turkish", r"\bışık\s+tut\w*",
         "Rhetorical verb: say what the result shows.", lang="tr"),
    rule("tr-attention", WEAK, "turkish", r"\bdikkat\s+çek\w*",
         "Rhetorical verb: check the subject.", lang="tr"),
    rule("tr-emphasize", WEAK, "turkish", r"\bvurgula\w*",
         "A person can emphasize; a result shows. Check the subject.", lang="tr"),
    rule("tr-not-only", STRONG, "turkish",
         r"\b(?:sadece|yalnızca|yalnız|salt)\b[^.;!?\n]{1,80}?\bdeğil(?:dir)?\b,?\s+"
         r"(?:aynı\s+zamanda|ayrıca|bilakis|bunun\s+yanı\s+sıra)\b",
         "Negative parallelism ('sadece X değil, aynı zamanda Y'): assert Y.", lang="tr"),
    rule("tr-ayrica", WEAK, "turkish", r"\bAyrıca\b",
         "Sentence-initial 'Ayrıca': delete it or merge the sentence.", flags=0, lang="tr",
         judge=initial_only),
    rule("tr-baglam", WEAK, "turkish", r"\bBu\s+bağlamda\b",
         "Transition filler: delete it unless the context shifts.", flags=0, lang="tr"),
    rule("tr-sonuc", WEAK, "turkish", r"\bSonuç\s+olarak\b",
         "Recap opener outside a conclusions section: end on the last claim.", flags=0,
         lang="tr", judge=initial_only),
    rule("tr-filler", WEAK, "turkish",
         r"\bkapsamlı\s+bir\s+şekilde\b|\bderinlemesine\b|\bçok\s+yönlü\b|\bzengin\s+bir\b",
         "Inflated descriptor: give a property a reader can check.", lang="tr"),
    rule("tr-key", WEAK, "turkish", r"\bkilit\s+(?:rol|önem|nokta|faktör|unsur|bileşen)\w*",
         DELETE_OR_SAY, lang="tr"),
]


# --------------------------------------------------------------------------
# Checks that need more than one regex
# --------------------------------------------------------------------------

SMALL_WORDS = {
    "a", "an", "the", "and", "or", "nor", "but", "of", "in", "on", "at", "to", "for",
    "by", "with", "from", "as", "into", "onto", "via", "vs", "versus", "per", "over",
    "under", "upon", "within", "without", "between", "near",
    "ve", "ile", "bir", "için", "veya", "ya", "da", "de",
}

RawHit = tuple  # (start, end, severity, rule_id, category, hint)


def is_title_case(title: str) -> bool:
    words = re.findall(r"[^\W\d_][\w'\u2019-]*", title)
    if any(w.lower() in SMALL_WORDS and w[0].isupper() for w in words[1:]):
        return True  # "Introduction And Motivation", "Analysis Of The Data"
    content = [
        w for w in words[1:]
        if w.lower() not in SMALL_WORDS and not (w.isupper() and len(w) > 1)
    ]
    if len(content) < 2:
        return False
    caps = [w for w in content if w[0].isupper()]
    return len(caps) >= 2 and len(caps) >= 0.75 * len(content)


def heading_hits(ctx: Ctx) -> list[RawHit]:
    if ctx.fmt == "md":
        pat, src = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", M), ctx.prose
    elif ctx.fmt == "tex":
        pat = re.compile(
            r"\\(?:part|chapter|section|subsection|subsubsection|paragraph)\*?"
            r"(?:\[[^\]]*\])?\{([^{}\n]*)\}"
        )
        src = ctx.base
    else:
        return []
    return [
        (m.start(1), m.end(1), CHECK, "title-case-heading", "heading",
         "Heading in title case: use sentence case unless the venue requires title case.")
        for m in pat.finditer(src) if is_title_case(m.group(1))
    ]


def quote_hits(ctx: Ctx) -> list[RawHit]:
    if ctx.fmt == "tex":
        return []
    src = ctx.prose
    straight_d = [m.start() for m in re.finditer(r'"', src)]
    curly_d = [m.start() for m in re.finditer("[\u201C\u201D]", src)]
    straight_a = [m.start() for m in re.finditer(r"(?<=\w)'(?=\w)", src)]
    curly_a = [m.start() for m in re.finditer("(?<=\\w)\u2019(?=\\w)", src)]
    hits: list[RawHit] = []
    if straight_d and curly_d:
        p = curly_d[0]
        hits.append((p, p + 1, WEAK, "mixed-double-quotes", "quotes",
                     f"Mixed double-quote styles ({len(straight_d)} straight, "
                     f"{len(curly_d)} curly): use the medium's style throughout."))
    elif curly_d:
        p = curly_d[0]
        hits.append((p, p + 1, CHECK, "curly-double-quotes", "quotes",
                     "Curly double quotes in a plain-text medium: fine only if the target "
                     "is typeset."))
    if straight_a and curly_a:
        p = curly_a[0]
        hits.append((p, p + 1, WEAK, "mixed-apostrophes", "quotes",
                     f"Mixed apostrophes ({len(straight_a)} straight, {len(curly_a)} "
                     f"curly): use one style."))
    return hits


def footnote_hits(ctx: Ctx) -> list[RawHit]:
    if ctx.fmt != "md":
        return []
    defined = set(re.findall(r"^[ \t]*\[\^([^\]\s]+)\]:", ctx.text, M))
    return [
        (m.start(), m.end(), STRONG, "orphan-footnote", "residue",
         "Footnote marker with no definition: tool residue or a lost note.")
        for m in re.finditer(r"\[\^([^\]\s]+)\](?!:)", ctx.prose)
        if m.group(1) not in defined
    ]


AI_REFERRAL = re.compile(r"(?:chatgpt\.com|openai|copilot|perplexity|claude|gemini)", I)


def tracking_hits(ctx: Ctx) -> list[RawHit]:
    hits: list[RawHit] = []
    for u in URL_RE.finditer(ctx.text):
        for t in TRACKING_RE.finditer(u.group(0)):
            hint = "Tracking parameter in a URL: strip it."
            if t.group(1).lower() == "utm_source" and AI_REFERRAL.match(t.group(2)):
                hint = ("Chatbot referral parameter: strip it; it marks the link as pasted "
                        "from an AI tool.")
            hits.append((u.start() + t.start() + 1, u.start() + t.end(), STRONG,
                         "tracking-param", "tracking", hint))
    return hits


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------

@dataclass
class Hit:
    line: int
    col: int
    severity: str
    rule: str
    category: str
    match: str
    hint: str
    start: int
    end: int


def detect_format(name: str, forced: str) -> str:
    if forced != "auto":
        return forced
    ext = Path(name).suffix.lower()
    if ext in {".tex", ".ltx", ".sty", ".cls", ".bbl"}:
        return "tex"
    if ext in {".md", ".markdown", ".mdx", ".qmd", ".rmd"}:
        return "md"
    return "txt"


def detect_lang(prose: str, forced: str) -> str:
    if forced != "auto":
        return forced
    letters = re.findall(r"[^\W\d_]", prose)
    turkish = re.findall("[ğĞşŞıİ]", prose)
    return "tr" if letters and len(turkish) / len(letters) > 0.004 else "en"


def scan_text(text: str, fmt: str, lang: str) -> tuple[list[Hit], str, int]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    base, prose = masked_views(text, fmt)
    lang = detect_lang(prose, lang)
    ctx = Ctx(text, base, prose, fmt, lang)

    raw: list[RawHit] = []
    for r in RULES:
        if fmt not in r.formats or (r.lang and r.lang != lang):
            continue
        src = ctx.base if r.on == "base" else ctx.prose
        for m in r.pattern.finditer(src):
            if m.end() == m.start():
                continue
            sev = r.judge(ctx, m, r.severity) if r.judge else r.severity
            if sev is not None:
                raw.append((m.start(), m.end(), sev, r.id, r.category, r.hint))
    for extra in (heading_hits, quote_hits, footnote_hits, tracking_hits):
        raw.extend(extra(ctx))

    # One hit per span: keep the strongest, then the longest. Hits that cover a
    # whole heading, a triad or a quote style sit outside this contest, so a
    # word-level hit inside them does not hide them.
    containers = {"heading", "triad", "quotes"}
    pool = sorted((h for h in raw if h[4] not in containers),
                  key=lambda h: (RANK[h[2]], -(h[1] - h[0]), h[0]))
    kept: list[RawHit] = []
    for h in pool:
        if all(h[1] <= k[0] or h[0] >= k[1] for k in kept):
            kept.append(h)
    kept.extend(h for h in raw if h[4] in containers)
    kept.sort(key=lambda h: (h[0], RANK[h[2]]))

    line_starts = [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]
    hits = []
    for start, end, sev, rid, cat, hint in kept:
        line = _bisect(line_starts, start)
        hits.append(Hit(line + 1, start - line_starts[line] + 1, sev, rid, cat,
                        text[start:end], hint, start, end))
    words = len(re.findall(r"[^\W\d_]+", prose))
    return hits, lang, words


def _bisect(starts: list[int], pos: int) -> int:
    lo, hi = 0, len(starts)
    while lo < hi:
        mid = (lo + hi) // 2
        if starts[mid] <= pos:
            lo = mid + 1
        else:
            hi = mid
    return lo - 1


def excerpt(text: str, start: int, end: int, width: int = 34) -> str:
    left = text[max(0, start - width):start]
    right = text[end:end + width]
    core = text[start:end]
    if len(core) > 60:
        core = core[:57] + "..."
    s = f"{left}[{core}]{right}"
    s = re.sub(r"\s+", " ", s).strip()
    return ("..." if start > width else "") + s + ("..." if end + width < len(text) else "")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Scan prose for surface signs of AI-generated writing.")
    ap.add_argument("files", nargs="*", help="files to scan; '-' reads standard input")
    ap.add_argument("--format", default="auto", choices=["auto", "md", "tex", "txt"])
    ap.add_argument("--lang", default="auto", choices=["auto", "en", "tr"])
    ap.add_argument("--min-severity", default=CHECK, choices=[STRONG, WEAK, CHECK])
    ap.add_argument("--max-per-rule", type=int, default=25)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list-rules", action="store_true")
    args = ap.parse_args(argv)

    if args.list_rules:
        for r in RULES:
            scope = ",".join(sorted(r.formats)) + (f",{r.lang}" if r.lang else "")
            print(f"{r.id:24} {r.severity:6} {r.category:14} [{scope}] {r.hint}")
        for rid, sev, cat, hint in [
            ("title-case-heading", CHECK, "heading", "Heading in title case."),
            ("mixed-double-quotes", WEAK, "quotes", "Mixed double-quote styles."),
            ("orphan-footnote", STRONG, "residue", "Footnote marker with no definition."),
            ("tracking-param", STRONG, "tracking", "Tracking parameter in a URL."),
        ]:
            print(f"{rid:24} {sev:6} {cat:14} [check] {hint}")
        return 0
    if not args.files:
        ap.print_usage(sys.stderr)
        return 2

    any_strong = False
    reports = []
    for name in args.files:
        try:
            text = sys.stdin.read() if name == "-" else Path(name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"{name}: cannot read ({exc})", file=sys.stderr)
            return 2
        fmt = detect_format(name, args.format)
        hits, lang, words = scan_text(text, fmt, args.lang)
        any_strong = any_strong or any(h.severity == STRONG for h in hits)
        counts = {s: sum(h.severity == s for h in hits) for s in RANK}
        shown = [h for h in hits if RANK[h.severity] <= RANK[args.min_severity]]
        reports.append((name, fmt, lang, words, counts, shown, text))

    if args.json:
        out = []
        for name, fmt, lang, words, counts, shown, _ in reports:
            out.append({
                "file": name, "format": fmt, "lang": lang, "words": words,
                "counts": counts,
                "hits": [{k: v for k, v in asdict(h).items() if k not in ("start", "end")}
                         for h in shown],
            })
        print(json.dumps({"files": out}, ensure_ascii=False, indent=2))
        return 1 if any_strong else 0

    for name, fmt, lang, words, counts, shown, text in reports:
        rate = (counts[STRONG] + counts[WEAK]) * 1000 / words if words else 0.0
        print(f"{name}  [{fmt}, {lang}, {words} words]  strong {counts[STRONG]}, "
              f"weak {counts[WEAK]}, check {counts[CHECK]}  "
              f"({rate:.1f} strong+weak per 1000 words)")
        groups: dict[tuple[str, str], list[Hit]] = {}
        for h in shown:
            groups.setdefault((h.severity, h.rule), []).append(h)
        for (sev, rid), group in sorted(groups.items(),
                                        key=lambda kv: (RANK[kv[0][0]], kv[1][0].start)):
            print(f"  {sev:6} {rid} ({len(group)}): {group[0].hint}")
            for h in group[:args.max_per_rule]:
                print(f"    {h.line}:{h.col:<5} {excerpt(text, h.start, h.end)}")
            if len(group) > args.max_per_rule:
                print(f"    (+{len(group) - args.max_per_rule} more)")
        if not shown:
            print("  no hits at this severity")
    return 1 if any_strong else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # output piped into head or less
        sys.exit(0)
