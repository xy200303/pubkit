#!/usr/bin/env python3
"""Scan Turkish prose for surface signs of AI-generated writing.

Usage:
  python3 scan_tr.py [options] FILE [FILE ...]
  python3 scan_tr.py --list-rules

Options:
  --format auto|md|tex|txt   input format (default: from the file extension)
  --min-severity LEVEL       strong, weak or check (default: check, i.e. all)
  --max-per-rule N           hits listed per rule in text output (default 25)
  --json                     machine-readable output

Pass "-" as FILE to read standard input, together with --format.

Turkish-specific handling:
  * Text is normalized to NFC, then case-folded with the Turkish pairs
    I -> i-dotless and I-dot -> i, so "KAPSAMLI" and "ISIK TUTMAK" match.
    The folded copy has the same length as the original, so line and column
    numbers refer to the file.
  * Rules match stems plus a suffix tail, because Turkish is agglutinative.
  * Code, math, URLs, comments, verbatim environments, macro definitions and
    LaTeX reference commands are blanked before matching.
  * Input must be UTF-8 Turkish with proper letters. ASCII-typed Turkish
    (onemli, ozet) is not recognized.

Severities:
  strong  near-certain tell: rebuild the sentence
  weak    candidate: judge it in context (technical senses are exempt)
  check   prompt for the manual check (connector density, converb chains,
          letter framing, heading style, decimal marks)

Exit status: 0 when no strong hit remains, 1 when at least one does, 2 on
errors. The candidate lists are extrapolations (see references/sources.md)
and the thresholds are uncalibrated. The scanner sees surface markers only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

STRONG, WEAK, CHECK = "strong", "weak", "check"
RANK = {STRONG: 0, WEAK: 1, CHECK: 2}
ALL_FORMATS = frozenset({"md", "tex", "txt"})
M, S = re.MULTILINE, re.DOTALL

URL_RE = re.compile(r"https?://[^\s<>\"'`)\]}]+")
TRACKING_RE = re.compile(
    r"[?&](utm_[a-z]+|wprov|fbclid|gclid|mc_cid|mc_eid|igshid)=([^&#\s]*)", re.I
)


# --------------------------------------------------------------------------
# Turkish case folding (length-preserving)
# --------------------------------------------------------------------------

def tr_fold(s: str) -> str:
    out = []
    for ch in s:
        if ch == "\u0130":  # I with dot above
            out.append("i")
        elif ch == "I":
            out.append("\u0131")  # dotless i
        else:
            low = ch.lower()
            out.append(low if len(low) == 1 else ch)
    return "".join(out)


# --------------------------------------------------------------------------
# Masking. Every mask keeps string length and newlines.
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
    re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", S),
    re.compile(r"<!--.*?-->", S),
    re.compile(r"(`{1,3})(?!`).*?(?<!`)\1(?!`)"),
    re.compile(r"\$\$.*?\$\$", S),
    re.compile(r"\\\[.*?\\\]", S),
    re.compile(r"\\\(.*?\\\)", S),
    re.compile(r"(?<![\\$\w])\$(?=[^\s$])[^$\n]*?(?<=[^\s\\])\$(?![\w$])"),
    re.compile(r"^[ \t]*\[[^\]\n]+\]:[ \t]*\S.*$", M),
    re.compile(r"\]\([^)\n]*\)"),
    re.compile(r"<https?://[^>\s]+>"),
    URL_RE,
]

TEX_BASE_MASKS = [
    re.compile(r"(?<!\\)%.*$", M),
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
    re.compile(r"(?<!\\)\$(?:[^$\\]|\\.)+?(?<!\\)\$", S),
    re.compile(
        r"^[ \t]*\\(?:(?:re)?newcommand|providecommand|def|let|DeclareMathOperator"
        r"|(?:re)?newenvironment|newtheorem|setcounter|setlength)\b.*$",
        M,
    ),
    re.compile(
        r"\\(?:cite[a-zA-Z]*|nocite|ref|eqref|autoref|[cC]ref|pageref|label|input|include"
        r"|includegraphics|bibliography|bibliographystyle|usepackage|RequirePackage"
        r"|documentclass|hypersetup|graphicspath|url|href|SI|si|unit|qty|num"
        r"|setmainlanguage|setotherlanguage|setmainfont|setsansfont|setmonofont"
        r"|usetranslation|selectlanguage)\*?(?:\[[^\]]*\])*\{[^{}]*\}"
    ),
    URL_RE,
]

TEX_PROSE_MASKS = [
    re.compile(r"\\(?:begin|end)\{[^}]*\}(?:\[[^\]]*\])?(?:\{[^}]*\})?"),
    re.compile(r"\\[A-Za-z@]+\*?"),
]


def masked_views(text: str, fmt: str) -> tuple[str, str]:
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
# Rules. Patterns are written in folded (lower-case, Turkish) form.
# --------------------------------------------------------------------------

@dataclass
class Ctx:
    text: str
    base: str
    prose: str
    basef: str
    prosef: str
    fmt: str

    @property
    def view(self) -> str:
        return self.basef if self.fmt == "tex" else self.prosef


Judge = Callable[[Ctx, "re.Match[str]", str], Optional[str]]


@dataclass
class Rule:
    id: str
    severity: str
    category: str
    pattern: "re.Pattern[str]"
    hint: str
    formats: frozenset = ALL_FORMATS
    judge: Optional[Judge] = None
    on: str = "prose"


def rule(id, severity, category, pattern, hint, flags=0, formats=ALL_FORMATS,
         judge=None, on="prose") -> Rule:
    return Rule(id, severity, category, re.compile(pattern, flags), hint,
                frozenset(formats), judge, on)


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
            return True
        return text[j] in ".!?"
    line_start = text.rfind("\n", 0, pos) + 1
    if LIST_PREFIX.fullmatch(text[line_start:pos]):
        return True
    return text[i] in ".!?"


def initial_only(ctx: Ctx, m, sev):
    return sev if sentence_initial(ctx.view, m.start()) else None


CITATION_RE = re.compile(
    r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{"
    r"|\[\d+(?:\s*[,\u2013-]\s*\d+)*\]"
    r"|\[@"
    r"|\([^()]{2,60}[,\s]\s*\d{4}[a-z]?\)"
    r"|\[\^"
)


def needs_citation(ctx: Ctx, m, sev):
    window = ctx.text[m.start():m.end() + 120]
    return None if CITATION_RE.search(window) else sev


HUMAN_SUBJECT = re.compile(
    r"(?:yazar\w*|biz|bizler|ben|araştırmacı\w*|hakem\w*|editör\w*|öğretmen\w*"
    r"|ve\s+ark\w*|et\s+al\w*)[^.!?\n]{0,25}$"
)


def human_subject(ctx: Ctx, m, sev):
    before = ctx.prosef[max(0, m.start() - 60):m.start()]
    return None if HUMAN_SUBJECT.search(before) else sev


FUNDING_NEAR = re.compile(r"destek|proje|tübitak|bap\b|fon\b|hibe|teşekkür", re.I)


def contribution_judge(ctx: Ctx, m, sev):
    around = ctx.prosef[max(0, m.start() - 100):m.end() + 100]
    return None if FUNDING_NEAR.search(around) else sev


CRITICAL_TECH = re.compile(
    r"\s+(?:sıcaklık|nokta|değer|akım|alan|eşik|kütle|üs|yarıçap|açı|hız|geçiş|bölge"
    r"|yoğunluk|basınç|boyut|yol|sönüm|kuplaj|bağlaşım|katsayı|gerilim|yük|frekans)"
)


def kritik_judge(ctx: Ctx, m, sev):
    return None if CRITICAL_TECH.match(ctx.prosef[m.end():m.end() + 25]) else sev


def dash_judge(ctx: Ctx, m, sev):
    start = ctx.prose.rfind("\n", 0, m.start()) + 1
    end = ctx.prose.find("\n", m.end())
    line = ctx.prose[start:end if end != -1 else len(ctx.prose)]
    if re.fullmatch(r"[\s|:\-\u2013\u2014_*]*", line):
        return None  # horizontal rule or table separator row
    if re.match(r"[ \t]*[\u2014\u2013-]\s", line) and m.start() - start <= len(line) - len(line.lstrip()):
        return None  # dialogue dash at line start
    return sev


ENDING_STEMS = (
    r"tüm\s+bu\s+zorluklara\s+rağmen|bütün\s+bu\s+zorluklara\s+rağmen"
    r"|geleceğe\s+umutla\s+bak\w*|parlak\s+bir\s+gelecek\w*|umut\s+vadeden\s+bir\s+gelecek\w*"
)

RULES: list[Rule] = [
    # ---- Claims
    rule("tr-role", STRONG, "claims",
         r"(?<!\w)(?:önemli|kritik|kilit|hayati|merkezi|belirleyici|temel|büyük)\s+(?:bir\s+)?"
         r"rol\w*\s+oyna\w*",
         "Significance frame: state what changes and by how much."),
    rule("tr-importance", STRONG, "claims",
         r"(?<!\w)(?:büyük|kritik|hayati|son\s+derece|ayrı)\s+(?:bir\s+)?önem\w*\s+"
         r"(?:taşı\w*|sahip\w*)|(?<!\w)önemli\s+bir\s+yer\w*\s+(?:tut\w*|sahip\w*)",
         "Significance frame: state the consequence."),
    rule("tr-symbolism", STRONG, "claims",
         r"(?<!\w)bir\s+kanıt\s+niteliğin\w*|(?<!\w)silinmez\s+iz\w*|(?<!\w)kökleri\s+derinlere"
         r"|(?<!\w)kalıcı\s+miras\w*|için\s+zemin\s+hazırla\w*",
         "Symbolism or legacy frame: state the fact and its date or number."),
    rule("tr-path", WEAK, "claims",
         r"(?<!\w)yolu\s+aç\w*|(?<!\w)dönüm\s+noktası|(?<!\w)gelişen\s+manzara\w*",
         "Possible symbolic frame ('paves the way', 'turning point'): keep only a literal sense."),
    rule("tr-promo", STRONG, "claims",
         r"(?<!\w)büyüleyici|(?<!\w)göz\s+alıcı|(?<!\w)nefes\s+kesici"
         r"|(?<!\w)mutlaka\s+görülmesi\s+gereken|(?<!\w)kendini\s+adamış|(?<!\w)kalbinde\s+yer\s+alan"
         r"|(?<!\w)zengin\s+bir\s+(?:kültürel\s+)?(?:doku|miras|mozaik)\w*",
         "Promotional wording: replace with a property a reader can check."),
    rule("tr-unique", WEAK, "claims", r"(?<!\w)eşsiz|(?<!\w)benzersiz",
         "Promotional adjective unless a mathematical sense ('benzersiz çözüm')."),
    rule("tr-importance-comment", STRONG, "claims",
         r"(?<!\w)belirtmekte\s+fayda\s+var\w*|(?<!\w)unutulmamalıdır\s+ki"
         r"|(?<!\w)şunu\s+belirtmek\s+gerekir\s+ki|(?<!\w)önemle\s+(?:belirt|vurgula)\w*"
         r"|(?<!\w)dikkat\s+edilmesi\s+gereken\s+(?:bir\s+)?nokta\w*"
         r"|(?<!\w)özellikle\s+vurgulanmalı\w*",
         "Comment on the text's own importance: delete it; placement carries emphasis."),
    rule("tr-note-that", WEAK, "claims", r"(?<!\w)belirtmek\s+gerekir\s+ki",
         "Importance commentary: delete unless the clause is the claim."),
    rule("tr-vague-attribution", STRONG, "claims",
         r"(?<!\w)araştırmalar\s+göster\w*|(?<!\w)uzmanlar\s+(?:belirt|vurgula|düşün|ifade)\w*"
         r"|(?<!\w)birçok\s+kaynak\w*|(?<!\w)çeşitli\s+çalışma\w*|(?<!\w)literatürde\s+sıkça",
         "Unnamed authority: name the source with a citation, or cut the claim.",
         judge=needs_citation),
    rule("tr-ending", STRONG, "claims", ENDING_STEMS,
         "Formulaic ending: stop after the last claim."),
    # ---- Rhetorical verbs and converb tails
    rule("tr-underline", STRONG, "verbs", r"(?<!\w)altını\s+çiz\w*",
         "Rhetorical verb ('underscores'): say what the result shows, with the quantity.",
         judge=human_subject),
    rule("tr-shed-light", WEAK, "verbs", r"(?<!\w)ışık\s+tut\w*",
         "Rhetorical verb: say what the result shows."),
    rule("tr-attention", WEAK, "verbs", r"(?<!\w)dikkat\s+çek\w*",
         "Rhetorical verb: check the subject.", judge=human_subject),
    rule("tr-emphasize", WEAK, "verbs", r"(?<!\w)vurgula\w*",
         "A person can emphasize; a result shows. Check the subject.", judge=human_subject),
    rule("tr-reveal", WEAK, "verbs",
         r"(?<!\w)gözler\s+önüne\s+ser\w*|(?<!\w)ortaya\s+koy\w*|(?<!\w)pekiştir\w*"
         r"|(?<!\w)zenginleştir\w*",
         "Rhetorical verb with a probable inanimate subject: state the quantity.",
         judge=human_subject),
    rule("tr-contribute", WEAK, "verbs", r"(?<!\w)katkı\w*\s+sağla\w*|(?<!\w)katkıda\s+bulun\w*",
         "Vague contribution claim: name the contribution.", judge=contribution_judge),
    rule("tr-converb-tail", WEAK, "verbs",
         r"(?<!\w)\w{2,}(?:erek|arak)\s+(?:[^.;!?\n]{0,60}?\s+)?"
         r"(?:katkı\w*\s+sağla\w*|katkıda\s+bulun\w*|boşluğ\w*\s+doldur\w*"
         r"|bakış\s+açısı\s+sun\w*|yol\s+göster\w*|ışık\s+tut\w*|zemin\s+hazırla\w*)",
         "Converb tail that interprets: make the inference its own sentence, or delete it."),
    # ---- Sentence templates
    rule("tr-not-only", STRONG, "templates",
         r"(?<!\w)(?:sadece|yalnızca|yalnız|salt)\b[^.;!?\n]{1,80}?\bdeğil(?:dir)?\b,?\s+"
         r"(?:aynı\s+zamanda|ayrıca|bilakis|bunun\s+yanı\s+sıra)\b",
         "Negative parallelism ('sadece X değil, aynı zamanda Y'): assert Y."),
    rule("tr-not-only-da", WEAK, "templates",
         r"(?<!\w)(?:sadece|yalnızca|yalnız)\b[^.;!?\n]{1,80}?\bdeğil(?:dir)?\b,\s+"
         r"[^.;!?\n]{1,60}?\b(?:de|da)\b",
         "Negative parallelism ('sadece X değil, Y de'): assert Y."),
    rule("tr-reveal-contrast", STRONG, "templates",
         r"(?<!\w)bu\s+(?:sadece\s+)?bir\s+[^\s,.;]+\s+değil(?:dir)?,\s+(?:bir\s+)?[^\s,.;]+",
         "Reveal frame ('Bu bir X değil, bir Y'): assert Y."),
    rule("tr-announce", STRONG, "templates",
         r"(?<!\w)gelin\b[^.!?\n]{0,60}?\w+(?:elim|alım)\b|(?<!\w)hadi\b[^.!?\n]{0,50}\bbakalım\b"
         r"|(?<!\w)işte\b[^.!?\n]{0,60}bilmeniz\s+gerekenler",
         "Announcement of the content: open with the first claim."),
    rule("tr-recap", WEAK, "templates",
         r"(?<!\w)(?:sonuç\s+olarak|özetle|kısacası|genel\s+olarak)\b",
         "Recap opener outside a conclusions section: end on the last claim.",
         judge=initial_only),
    rule("tr-balanced", WEAK, "templates",
         r"(?<!\w)bir\s+yandan\b[^.!?]{1,200}?\bdiğer\s+yandan\b",
         "Balanced pair as default shape: use only when two real sides exist."),
    rule("tr-interplay", WEAK, "templates",
         r"(?<!\w)karmaşık\s+etkileşim\w*|(?<!\w)girift\w*|(?<!\w)ilişkiler\s+ağı"
         r"|(?<!\w)çok\s+katmanlı",
         "Vague relation: name the coupling or dependence."),
    # ---- Connectors and fillers
    rule("tr-connector", WEAK, "connectors",
         r"(?<!\w)(?:ayrıca|buna\s+ek\s+olarak|bu\s+bağlamda|bu\s+doğrultuda|bu\s+çerçevede"
         r"|bu\s+kapsamda)\b",
         "Sentence-initial connector: delete it or merge the sentences.", judge=initial_only),
    rule("tr-filler", WEAK, "connectors",
         r"(?<!\w)kapsamlı\s+bir\s+şekilde|(?<!\w)çok\s+yönlü|(?<!\w)bütüncül"
         r"|(?<!\w)çığır\s+açan|(?<!\w)dönüştürücü|(?<!\w)yenilikçi|(?<!\w)en\s+son\s+teknoloji"
         r"|(?<!\w)sinerji\w*|(?<!\w)derinlemesine(?!\s+(?:görüşme|mülakat))",
         "Inflated descriptor: give a property a reader can check."),
    rule("tr-key", WEAK, "connectors",
         r"(?<!\w)kilit\s+(?:rol|önem|nokta|faktör|unsur|bileşen)\w*",
         "Intensifier: delete it, or say what fails without it."),
    rule("tr-critical", WEAK, "connectors", r"(?<!\w)(?:kritik|hayati)\b",
         "Intensifier unless a technical sense (kritik sıcaklık, kritik nokta).",
         judge=kritik_judge),
    rule("tr-vague-quantity", CHECK, "connectors",
         r"(?<!\w)söz\s+konusu|(?<!\w)bir\s+dizi\b|(?<!\w)çeşitli\b|(?<!\w)giderek\s+artan"
         r"|(?<!\w)önemli\s+ölçüde",
         "Common filler: keep only with a referent or a number."),
    # ---- Register
    rule("tr-chat", STRONG, "register",
         r"(?<!\w)(?:elbette|tabii\s+ki)\b\s*[!,]|(?<!\w)harika\s+bir\s+soru"
         r"|(?<!\w)çok\s+yerinde\s+bir\s+soru|(?<!\w)kesinlikle\s+haklısınız"
         r"|(?<!\w)umarım\s+(?:bu\s+)?yardımcı\s+olmuştur|(?<!\w)başka\s+bir\s+sorunuz\s+olursa"
         r"|(?<!\w)yardımcı\s+olabileceğim\s+başka|(?<!\w)yardıma\s+ihtiyacınız\s+olursa"
         r"|(?<!\w)yardımcı\s+olabilir\s+miyim|(?<!\w)ister\s+misiniz\s*\?"
         r"|(?<!\w)isterseniz\b[^.!?\n]{0,80}?\b(?:hazırlayabilirim|yazabilirim"
         r"|detaylandırabilirim|açıklayabilirim|genişletebilirim)",
         "Chat residue: delete it; write a next step as a recommendation."),
    rule("tr-self", STRONG, "register",
         r"(?<!\w)yapay\s+zek[aâ]\s+(?:tabanlı\s+)?(?:bir\s+)?(?:dil\s+modeli|asistan\w*)\s+olarak"
         r"|(?<!\w)bir\s+yapay\s+zek[aâ]\s+olarak|(?<!\w)ben\s+bir\s+(?:yapay\s+zek[aâ]|dil\s+modeli)"
         r"|(?<!\w)eğitim\s+verilerim\w*|(?<!\w)bilgi\s+kesme\s+tarihim",
         "Self-reference: remove it from a deliverable."),
    rule("tr-cutoff", STRONG, "register",
         r"(?<!\w)bilgi(?:m|lerim)\b[^.\n]{0,40}\btarihine\s+kadar"
         r"|(?<!\w)ayrıntılı\s+bilgi\s+sınırlıdır|(?<!\w)yaygın\s+olarak\s+belgelenmemiştir"
         r"|(?<!\w)kamuya\s+açık\s+kaynaklarda\s+sınırlı",
         "Cutoff or source-gap boilerplate: name the unknown fact once, with where it was sought."),
    rule("tr-available-info", WEAK, "register", r"(?<!\w)mevcut\s+bilgilere\s+göre",
         "Source-gap boilerplate unless the sources are named."),
    rule("tr-placeholder", STRONG, "register",
         r"\[(?:adınız|ad\s+soyad|soyadınız|kurum\s+adı|tarih|şirket\s+adı|isim|e-?posta)\]"
         r"|(?<!\w)xx[./]xx[./](?:20)?(?:xx|\d\d)\b|…/…/20…",
         "Unfilled template slot: fill it or list it as an open question."),
    rule("tr-letter-frame", CHECK, "register",
         r"^[ \t]*(?:konu|ilgi)\s*:|^[ \t]*sayın\b|(?<!\w)saygılarımla\b",
         "Letter framing: fine in official correspondence, delete elsewhere.", flags=M),
    # ---- Residue
    rule("tool-residue", STRONG, "residue",
         r"turn\d+(?:search|view|news|image)\d+|contentreference\[oaicite:\d+\]|oai_citation"
         r"|\bciteturn\d+\w*|\[(?:web|attached_file|file):\d+\]|grok_card",
         "Tool residue from a chatbot citation system: strip it and verify the claim."),
    # ---- Formatting
    rule("em-dash", STRONG, "typography",
         "\u2014|---|\\s\u2013\\s|(?<=\\s)--(?=\\s)",
         "Dash used as a parenthetical or punchline: comma, colon, parentheses or a new sentence.",
         judge=dash_judge),
    rule("bold-run", WEAK, "typography", r"\*\*[^*\n]+\*\*|__[^_\n]+__",
         "Bold in running text: allowed only for a term at its definition.",
         formats={"md", "txt"}),
    rule("inline-header-list", STRONG, "typography",
         r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?:\*\*|__)[^*_\n]{1,60}?(?::(?:\*\*|__)|(?:\*\*|__):)",
         "Inline-header list: use a table or numbered sentences.",
         flags=M, formats={"md", "txt"}),
    rule("tex-inline-header", STRONG, "typography",
         r"\\item(?:\[[^\]]*\])?\s*\\textbf\{[^{}]*\}",
         "Inline-header list item: use a table or numbered sentences.",
         formats={"tex"}, on="base"),
    rule("tex-bold", WEAK, "typography", r"\\textbf\{",
         "Bold in running text: allowed only for a term at its definition.",
         formats={"tex"}, on="base"),
    rule("emoji", STRONG, "typography",
         "[\U0001F000-\U0001FAFF\u2600-\u2608\u260A-\u27BF\u2B00-\u2BFF\uFE0F]",
         "Emoji in prose."),
    rule("tex-straight-quotes", WEAK, "typography", r'"',
         'Straight double quote in LaTeX: use \\enquote{} (csquotes) or typed typographic quotes.',
         formats={"tex"}),
    rule("tr-apa-ampersand", WEAK, "citations",
         r"\([^()]{2,60}\s&\s[^()]{2,40}[,\s]\s*\d{4}[a-z]?\)",
         "Ampersand in a Turkish-language citation: APA 7 Turkish text uses 've'."),
]


# --------------------------------------------------------------------------
# Checks that need more than one regex
# --------------------------------------------------------------------------

RawHit = tuple  # (start, end, severity, rule_id, category, hint)

SMALL_WORDS = {"ve", "ile", "bir", "için", "veya", "ya", "da", "de", "ki", "mi", "mı",
               "mu", "mü", "gibi", "kadar"}


def heading_class(title: str) -> Optional[str]:
    words = re.findall(r"[^\W\d_][\w'\u2019-]*", title)
    content = [w for w in words[1:]
               if tr_fold(w) not in SMALL_WORDS and not (w.isupper() and len(w) > 1)]
    if len(content) < 2:
        return None
    caps = [w for w in content if w[0].isupper()]
    if len(caps) >= 0.75 * len(content):
        return "title"
    if len(caps) <= 0.25 * len(content):
        return "sentence"
    return None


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
    found = []
    for m in pat.finditer(src):
        cls = heading_class(m.group(1))
        if cls:
            found.append((m.start(1), m.end(1), cls))
    kinds = {c for _, _, c in found}
    if len(kinds) == 2:
        title_n = sum(c == "title" for *_, c in found)
        minority = "title" if title_n <= len(found) - title_n else "sentence"
        s, e, _ = next(f for f in found if f[2] == minority)
        return [(s, e, WEAK, "mixed-heading-case", "heading",
                 "Headings mix title style and sentence style: use one style, set by the venue.")]
    if kinds == {"title"}:
        s, e, _ = found[0]
        return [(s, e, CHECK, "title-style-headings", "heading",
                 "All headings in title style: correct for the APA 7 Turkish adaptation and for "
                 "venues that require it; otherwise use sentence case.")]
    return []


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
                     f"{len(curly_d)} curly): use one style."))
    if straight_a and curly_a:
        p = curly_a[0]
        hits.append((p, p + 1, WEAK, "mixed-apostrophes", "quotes",
                     f"Mixed apostrophes ({len(straight_a)} straight, {len(curly_a)} "
                     f"curly) before suffixes: use one style."))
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


AI_REFERRAL = re.compile(r"(?:chatgpt\.com|openai|copilot|perplexity|claude|gemini)", re.I)


def tracking_hits(ctx: Ctx) -> list[RawHit]:
    hits: list[RawHit] = []
    for u in URL_RE.finditer(ctx.text):
        for t in TRACKING_RE.finditer(u.group(0)):
            hint = "Tracking parameter in a URL: strip it."
            if t.group(1).lower() == "utm_source" and AI_REFERRAL.match(t.group(2)):
                hint = "Chatbot referral parameter: strip it."
            hits.append((u.start() + t.start() + 1, u.start() + t.end(), STRONG,
                         "tracking-param", "tracking", hint))
    return hits


ABBREV = re.compile(r"\b(?:örn|vb|vs|bkz|dr|prof|doç|arş|gör|öğr|yy|no|sy|ss|cilt|c|s|şek|tab)\.")
CONNECTOR_START = re.compile(
    r"\s*(?:[-*+]\s+|\d+[.)]\s+)?[\"'\u201C\u2018(\[]*"
    r"(?:ayrıca|buna\s+ek\s+olarak|bu\s+(?:bağlamda|doğrultuda|çerçevede|kapsamda)"
    r"|bununla\s+birlikte|öte\s+yandan|dolayısıyla|nitekim|sonuç\s+olarak|özetle)\b"
)
MAKTADIR = re.compile(r"\w+(?:mak|mek)t(?:a|e)d(?:ı|i|u|ü)r(?:lar|ler)?\b")
CONVERB = re.compile(r"(?<!\w)\w{2,}(?:erek|arak)\b")


def sentence_spans(prosef: str) -> list[tuple[int, int]]:
    prot = ABBREV.sub(lambda m: m.group(0)[:-1] + "\u2219", prosef)
    spans = []
    for m in re.finditer(r"[^.!?\n]+[.!?]*", prot):
        if re.search(r"\w", m.group(0)):
            spans.append((m.start(), m.end()))
    return spans


@dataclass
class Metrics:
    sentences: int = 0
    maktadir_share: float = 0.0
    connector_share: float = 0.0
    converbs_per_sentence: float = 0.0


def metric_hits(ctx: Ctx) -> tuple[list[RawHit], Metrics]:
    spans = sentence_spans(ctx.prosef)
    n = len(spans)
    met = Metrics(sentences=n)
    hits: list[RawHit] = []
    if n == 0:
        return hits, met
    mk = conn = cv_total = 0
    for s, e in spans:
        seg = ctx.prosef[s:e]
        mk += bool(MAKTADIR.search(seg))
        conn += bool(CONNECTOR_START.match(seg))
        k = len(CONVERB.findall(seg))
        cv_total += k
        if k >= 3:
            hits.append((s + len(seg) - len(seg.lstrip()), e, CHECK, "converb-chain", "density",
                         f"{k} -erek/-arak converbs in one sentence: split it and keep only "
                         "converbs that state a mechanism."))
    met.maktadir_share = mk / n
    met.connector_share = conn / n
    met.converbs_per_sentence = cv_total / n
    if n >= 10 and met.maktadir_share > 0.6:
        hits.append((0, 0, CHECK, "density-maktadir", "density",
                     f"-maktadır in {met.maktadir_share:.0%} of {n} sentences: formal register is "
                     "fine, but vary the verb forms where the sentence allows it."))
    if n >= 8 and met.connector_share > 0.35:
        hits.append((0, 0, CHECK, "density-connectors", "density",
                     f"{met.connector_share:.0%} of {n} sentences open with a connector: delete "
                     "the ones that mark no logical step."))
    return hits, met


def decimal_hits(ctx: Ctx) -> list[RawHit]:
    comma = re.search(r"(?<![\d.,])\d{1,3},\d{1,3}(?![\d,])", ctx.prose)
    point = re.search(r"(?<![\d.,])\d{1,3}\.\d{1,2}(?![\d.])", ctx.prose)
    if comma and point:
        return [(point.start(), point.end(), CHECK, "mixed-decimal-mark", "typography",
                 "Decimal comma and decimal point both occur in prose: keep the document's own "
                 "mark (check whether the point is a section number or a thousands separator).")]
    return []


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


def scan_text(text: str, fmt: str) -> tuple[list[Hit], int, Metrics, str]:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    base, prose = masked_views(text, fmt)
    ctx = Ctx(text, base, prose, tr_fold(base), tr_fold(prose), fmt)

    raw: list[RawHit] = []
    for r in RULES:
        if fmt not in r.formats:
            continue
        src = ctx.basef if r.on == "base" else ctx.prosef
        for m in r.pattern.finditer(src):
            if m.end() == m.start():
                continue
            sev = r.judge(ctx, m, r.severity) if r.judge else r.severity
            if sev is not None:
                raw.append((m.start(), m.end(), sev, r.id, r.category, r.hint))
    for extra in (heading_hits, quote_hits, footnote_hits, tracking_hits, decimal_hits):
        raw.extend(extra(ctx))
    density, metrics = metric_hits(ctx)

    containers = {"heading", "quotes", "density"}
    pool = sorted((h for h in raw if h[4] not in containers),
                  key=lambda h: (RANK[h[2]], -(h[1] - h[0]), h[0]))
    kept: list[RawHit] = []
    for h in pool:
        if all(h[1] <= k[0] or h[0] >= k[1] for k in kept):
            kept.append(h)
    kept.extend(h for h in raw if h[4] in containers)
    kept.extend(density)
    kept.sort(key=lambda h: (h[0], RANK[h[2]]))

    line_starts = [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]
    hits = []
    for start, end, sev, rid, cat, hint in kept:
        line = _bisect(line_starts, start)
        hits.append(Hit(line + 1, start - line_starts[line] + 1, sev, rid, cat,
                        text[start:end], hint, start, end))
    words = len(re.findall(r"[^\W\d_]+", prose))
    return hits, words, metrics, text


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


def turkish_share(text: str) -> float:
    letters = re.findall(r"[^\W\d_]", text)
    special = re.findall("[ğĞşŞıİ]", text)
    return len(special) / len(letters) if letters else 0.0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Scan Turkish prose for surface signs of AI-generated writing.")
    ap.add_argument("files", nargs="*", help="files to scan; '-' reads standard input")
    ap.add_argument("--format", default="auto", choices=["auto", "md", "tex", "txt"])
    ap.add_argument("--min-severity", default=CHECK, choices=[STRONG, WEAK, CHECK])
    ap.add_argument("--max-per-rule", type=int, default=25)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list-rules", action="store_true")
    args = ap.parse_args(argv)

    if args.list_rules:
        for r in RULES:
            print(f"{r.id:24} {r.severity:6} {r.category:12} [{','.join(sorted(r.formats))}] {r.hint}")
        for rid, sev, cat, hint in [
            ("mixed-heading-case", WEAK, "heading", "Headings mix title and sentence style."),
            ("title-style-headings", CHECK, "heading", "All headings in title style."),
            ("mixed-double-quotes", WEAK, "quotes", "Mixed double-quote styles."),
            ("mixed-apostrophes", WEAK, "quotes", "Mixed apostrophes before suffixes."),
            ("orphan-footnote", STRONG, "residue", "Footnote marker with no definition."),
            ("tracking-param", STRONG, "tracking", "Tracking parameter in a URL."),
            ("mixed-decimal-mark", CHECK, "typography", "Decimal comma and point both used."),
            ("converb-chain", CHECK, "density", "Three or more converbs in one sentence."),
            ("density-maktadir", CHECK, "density", "-maktadır in most sentences."),
            ("density-connectors", CHECK, "density", "Many sentences open with a connector."),
        ]:
            print(f"{rid:24} {sev:6} {cat:12} [check] {hint}")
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
        hits, words, metrics, ntext = scan_text(text, fmt)
        if words >= 60 and turkish_share(ntext) < 0.004:
            print(f"{name}: few Turkish letters found; this scanner expects UTF-8 Turkish with "
                  "proper letters (ASCII-typed Turkish is not recognized).", file=sys.stderr)
        any_strong = any_strong or any(h.severity == STRONG for h in hits)
        counts = {s: sum(h.severity == s for h in hits) for s in RANK}
        shown = [h for h in hits if RANK[h.severity] <= RANK[args.min_severity]]
        reports.append((name, fmt, words, counts, shown, ntext, metrics))

    if args.json:
        out = []
        for name, fmt, words, counts, shown, _, metrics in reports:
            out.append({
                "file": name, "format": fmt, "words": words, "counts": counts,
                "metrics": asdict(metrics),
                "hits": [{k: v for k, v in asdict(h).items() if k not in ("start", "end")}
                         for h in shown],
            })
        print(json.dumps({"files": out}, ensure_ascii=False, indent=2))
        return 1 if any_strong else 0

    for name, fmt, words, counts, shown, text, metrics in reports:
        rate = (counts[STRONG] + counts[WEAK]) * 1000 / words if words else 0.0
        print(f"{name}  [{fmt}, tr, {words} words]  strong {counts[STRONG]}, "
              f"weak {counts[WEAK]}, check {counts[CHECK]}  "
              f"({rate:.1f} strong+weak per 1000 words)")
        print(f"  metrics: {metrics.sentences} sentences; -maktadır in "
              f"{metrics.maktadir_share:.0%}; connector-initial {metrics.connector_share:.0%}; "
              f"{metrics.converbs_per_sentence:.2f} converbs per sentence")
        groups: dict[tuple[str, str], list[Hit]] = {}
        for h in shown:
            groups.setdefault((h.severity, h.rule), []).append(h)
        for (sev, rid), group in sorted(groups.items(),
                                        key=lambda kv: (RANK[kv[0][0]], kv[1][0].start)):
            print(f"  {sev:6} {rid} ({len(group)}): {group[0].hint}")
            for h in group[:args.max_per_rule]:
                if h.end > h.start:
                    print(f"    {h.line}:{h.col:<5} {excerpt(text, h.start, h.end)}")
            if len(group) > args.max_per_rule:
                print(f"    (+{len(group) - args.max_per_rule} more)")
        if not shown:
            print("  no hits at this severity")
    return 1 if any_strong else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
