"""Typo tolerance for study questions: misspelled words are corrected against the library's own vocabulary.

"Where is the mouth on the pleuobrachia?" finds nothing by keyword, and the agent's coverage check treats an unknown
word as the strongest sign the notes don't cover the question, so one typo used to turn an answerable question into
"not in your documents". Correcting only *to words that occur in your documents* keeps this safe: a word the notes
never use and that isn't a near-miss of one (a genuinely off-topic term) is left alone, so honest refusals stay.
Measured in docs/study-retrieval-eval.md.
"""
import re
from collections import Counter

_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
MIN_LEN = 5  # shorter words have too many neighbours ("cat" -> "car", "act") to correct safely


def max_edits(n: int) -> int:
    """One typo in a 5-7 letter word, two in longer ones."""
    return 1 if n < 8 else 2


def edit_distance(a: str, b: str, limit: int) -> int:
    """Damerau-Levenshtein (optimal string alignment): a swapped pair of letters is one edit, the commonest phone
    typo. Stops early once every path exceeds `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


class Vocabulary:
    def __init__(self, texts: list[str]):
        counts: Counter[str] = Counter()
        for t in texts:
            counts.update(w for w in _WORD.findall(t.lower()) if not w.isdigit())
        self.counts = counts
        self._by_len: dict[int, list[str]] = {}
        for w in counts:
            if len(w) >= MIN_LEN - 1:
                self._by_len.setdefault(len(w), []).append(w)
        self._memo: dict[str, str | None] = {}

    def correct(self, word: str) -> str | None:
        """The library word this is a likely typo of, or None (known word, too short, or no close match)."""
        w = word.lower()
        if w in self.counts or len(w) < MIN_LEN or w.isdigit():
            return None
        if w in self._memo:
            return self._memo[w]
        k = max_edits(len(w))
        # Cheap filters first (length, then shared letters), exact edit distance on the few that remain.
        pool = [c for n in range(len(w) - k, len(w) + k + 1) for c in self._by_len.get(n, ())]
        letters = set(w)
        pool = [c for c in pool if len(letters ^ set(c)) <= 2 * k]
        scored = [(d, -self.counts[c], c) for c in pool if (d := edit_distance(w, c, k)) <= k]
        # Closest first; among equals, the word the notes use most (a typo of a term you study is likelier).
        out = min(scored)[2] if scored else None
        if len(self._memo) > 5000:
            self._memo.clear()
        self._memo[w] = out
        return out

    def fix(self, text: str) -> tuple[str, dict[str, str]]:
        """The text with likely typos replaced, and {typo: correction}."""
        fixes: dict[str, str] = {}

        def sub(m: re.Match) -> str:
            c = self.correct(m.group(0))
            if c is None:
                return m.group(0)
            fixes[m.group(0)] = c
            return c

        return re.sub(r"[A-Za-z0-9]+", sub, text), fixes
