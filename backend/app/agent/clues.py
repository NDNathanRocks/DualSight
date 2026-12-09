"""Turn a question into atomic clues: the things an answer must be backed by.

Rule-based and deterministic, so the search loop runs offline, in CI and in demo mode at zero token cost.
A clue is one clause of the question. Figures the user supplied ("my rent is $2,000") are *given*: they are
inputs to the answer, not facts to look up, so they are shown but never searched. Years and codes (2023, RTB-7,
EU261) are *literal* constraints: a passage only covers the clue if it contains them, which is what stops a 2025
figure being passed off as the 2023 one. Hedged clauses ("I think it was...") are low-confidence: the agent may
drop them when nothing matches, because people misremember details.
"""
import re
from dataclasses import dataclass, field

_STOP = frozenset(
    "a an the of to in on for and or is are be by with at as it its this that these those from into onto "
    "i me my we us our you your he him his she her they them their am was were been being do does did doing "
    "have has had having will would can could should shall may might must if then than so also too very just "
    "what which who whom whose how when where why there here about any some all each every both either neither "
    "much many more most less least own same such only not no nor yes get got gets getting go goes went "
    "say says said tell know want need like one ones thing things way actually really still now ok okay "
    "please thanks thank whether else instead meanwhile altogether total".split()
)
_WORD = re.compile(r"[a-z0-9][a-z0-9'-]*")
_HEDGE = re.compile(
    r"\b(i think|i believe|i guess|i'm not sure|im not sure|not sure|maybe|probably|perhaps|might have|might be|"
    r"or so|something like|if i remember|i recall|kind of|sort of|or maybe)\b",
    re.I,
)
# Clause boundaries inside a sentence. Kept conservative: commas alone are not boundaries ("on a $10,000 fee").
_CLAUSE = re.compile(
    r",\s+(?:and|or|but|then)\s+|;\s+|\s+and\s+(?=(?:what|how|which|when|who|is|are|can|does|do|will|should|why)\b)", re.I
)
_SENTENCE = re.compile(r"(?<=[.?!])\s+")
_FIGURE = re.compile(
    r"(?<![\w-])(?:[$€£]\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:%|percent|hours?|hrs?|days?|weeks?|months?|years?|"
    r"kg|g|mg|kcal|km|minutes?|cad|usd|eur|euros?|dollars?)?)(?![\w-])",
    re.I,
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_CODE = re.compile(r"\b(?:[A-Z]{1,5}-?\d{1,4}[A-Z]?|[A-Z]{2,}\d*)\b")
_CAPS = re.compile(r"\b(?:[A-Z][a-z0-9&'-]+(?:\s+(?:of|de|la|&)?\s*[A-Z][a-z0-9&'-]+)+|[A-Z][a-z]{2,}(?:-[A-Z][a-z]+)+)")
_SENTENCE_START_WORDS = frozenset("I'm Im My What How Is Can Does Do Which When Who Why Are Should I We Our The A An If".split())
# Words that never make a clause worth searching on their own.
_FILLER = frozenset("allowed acceptable valid okay right correct true false happen happens".split())


def stem(token: str) -> str:
    """Truncation stemmer: 5-character prefixes. Crude, but conflates delay/delayed, compensation/compensated."""
    t = token.lower().strip("'-")
    if t.endswith("'s"):
        t = t[:-2]
    return t[:5] if len(t) > 5 else t


def content_tokens(text: str) -> list[str]:
    """Lower-cased content words (stopwords and bare numbers removed), unstemmed, in order."""
    out: list[str] = []
    for w in _WORD.findall(text.lower()):
        w = w.strip("'-")
        if len(w) < 2 or w in _STOP or w.replace(".", "").replace(",", "").isdigit():
            continue
        out.append(w)
    return out


@dataclass
class Clue:
    id: str
    text: str
    query: str  # what the search tools are given (the clause plus the question's anchors)
    tokens: list[str]  # stemmed content tokens the evidence must share
    literals: list[str] = field(default_factory=list)  # years / codes that must appear verbatim
    anchors: list[str] = field(default_factory=list)  # named entities mentioned in this clause
    given: list[str] = field(default_factory=list)  # user-supplied figures (inputs, not lookups)
    confidence: str = "high"  # "high" | "low" (hedged)
    status: str = "uncovered"  # uncovered | partial | covered | dropped

    def public(self) -> dict:
        return {
            "id": self.id, "text": self.text, "confidence": self.confidence, "status": self.status,
            "anchors": self.anchors, "literals": self.literals, "given": self.given,
        }


def _anchors(text: str) -> list[str]:
    found: list[str] = []
    for m in _CAPS.finditer(text):
        words = m.group(0).split()
        while words and words[0] in _SENTENCE_START_WORDS:
            words = words[1:]
        if len(words) >= 1 and (len(words) > 1 or "-" in words[0]):
            found.append(" ".join(words))
    for m in _CODE.finditer(text):
        tok = m.group(0)
        if tok not in ("I", "A") and not _YEAR.fullmatch(tok) and (any(ch.isdigit() for ch in tok) or len(tok) >= 3):
            found.append(tok)
    return list(dict.fromkeys(found))


def _givens(text: str) -> list[str]:
    out = []
    for m in _FIGURE.finditer(text):
        g = m.group(0).strip()
        if not any(ch.isdigit() for ch in g) or _YEAR.fullmatch(g):
            continue
        out.append(g)
    return list(dict.fromkeys(out))


def split_clauses(question: str) -> list[str]:
    parts: list[str] = []
    for sentence in _SENTENCE.split(question.strip()):
        for clause in _CLAUSE.split(sentence):
            clause = clause.strip(" ,.?!:;\"'")
            if clause:
                parts.append(clause)
    return parts


def _thin(text: str, need: int) -> bool:
    return len([t for t in content_tokens(text) if t not in _FILLER]) < need


def extract_clues(question: str, max_clues: int = 6) -> list[Clue]:
    """One clue per clause. A thin clause (one content word, e.g. "is that allowed") is folded into its sentence's
    other clause; a whole sentence may be a one-word clue ("How much compensation do we get?")."""
    merged: list[str] = []
    for sentence in _SENTENCE.split(question.strip()):
        parts: list[str] = []
        for clause in _CLAUSE.split(sentence):
            clause = clause.strip(" ,.?!:;\"'")
            if not clause:
                continue
            if parts and (_thin(clause, 2) or _thin(parts[-1], 2)):
                parts[-1] = f"{parts[-1]}, {clause}"
            else:
                parts.append(clause)
        for part in parts:
            if _thin(part, 1) and merged:
                merged[-1] = f"{merged[-1]}. {part}"
            elif part:
                merged.append(part)
    if not merged:
        merged = [question.strip()]

    all_anchors = _anchors(question)
    clues: list[Clue] = []
    for text in merged[:max_clues]:
        anchors = _anchors(text)
        codes = [a for a in anchors if _CODE.fullmatch(a) and any(ch.isdigit() for ch in a)]
        literals = list(dict.fromkeys(_YEAR.findall(text) + codes))
        toks = list(dict.fromkeys(stem(t) for t in content_tokens(text) if t not in _FILLER))
        # A clause that refers back ("that sauce", "it") is searched with the question's named things attached.
        extra = [a for a in all_anchors if a not in anchors]
        query = text + (" " + " ".join(extra) if extra else "")
        clues.append(
            Clue(
                id=f"c{len(clues) + 1}", text=text, query=query, tokens=toks or [stem(text)], literals=literals,
                anchors=anchors, given=_givens(text), confidence="low" if _HEDGE.search(text) else "high",
            )
        )
    return clues
