"""The agent's search loop: pick a tool per clue, search, score every passage against every clue, decide whether the
evidence is sufficient, and if not, rewrite the queries for the uncovered clues and go again (at most 3 rounds).

Everything here is deterministic and LLM-free, so it costs no tokens, runs offline, and is what the CI evaluation
measures. Coverage is a precise check rather than "the passage looks relevant": a clue is covered only when a
passage shares most of its IDF-weighted content words, contains any year or code the clue names verbatim, and
mentions the named thing the clue is about. That distinction (relevant vs. sufficient) is what lets the agent say
"not enough evidence" instead of answering from a passage about the wrong year or the wrong vendor.

Tools:
    exact_search    BM25 plus a literal boost for codes, figures and names (IDs, "RTB-7", "Helix")
    meaning_search  dense embeddings only (paraphrases, everyday wording)
    hybrid_search   the pipeline's RRF fusion of both
    table_lookup    rows of the corpus's declared tables, matched by row name (a small semantic layer: the table
                    headers define the metrics, rows define the items; no free-form SQL)
"""
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.agent.clues import Clue, content_tokens, extract_clues, stem

COVERED = 0.6
PARTIAL = 0.35
MAX_ROUNDS = 3
MAX_TOOL_CALLS = 12
EVIDENCE_CAP = 6
PER_CALL_K = 3

_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|(.+)\|\s*$")


@dataclass
class TableRow:
    chunk_idx: int
    name: str
    line: str
    name_tokens: frozenset[str]


@dataclass
class CorpusStats:
    """Per-domain statistics, computed once: stemmed token sets, IDF, chunk vectors and table rows."""

    stems: list[frozenset[str]]
    idf: dict[str, float]
    max_idf: float
    vecs: np.ndarray
    rows: list[TableRow]


def corpus_stats(runtime: Any, embedder: Any) -> CorpusStats:
    cached = getattr(runtime, "_agent_stats", None)
    if cached is not None:
        return cached
    chunks = runtime.chunks
    stems = [frozenset(stem(t) for t in content_tokens(c.text)) for c in chunks]
    n = len(chunks)
    df: dict[str, int] = {}
    for s in stems:
        for t in s:
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + n / d) for t, d in df.items()}
    rows: list[TableRow] = []
    for i, c in enumerate(chunks):
        for line in c.text.splitlines():
            m = _ROW.match(line.strip())
            if not m:
                continue
            name = m.group(1).strip()
            if name.lower() in ("item", "---") or set(name) <= set("-: "):
                continue
            base = re.sub(r"\(.*?\)", "", name)
            rows.append(TableRow(i, name, line.strip(), frozenset(stem(t) for t in content_tokens(base))))
    vecs = getattr(runtime, "vecs", None)  # precomputed chunk embeddings (the study library stores them)
    if vecs is None or len(vecs) != n:
        vecs = embedder.embed([c.text for c in chunks])
    stats = CorpusStats(stems, idf, math.log(1 + n), vecs, rows)
    try:
        runtime._agent_stats = stats
    except AttributeError:  # pragma: no cover - frozen runtimes just recompute
        pass
    return stats


@dataclass
class ToolCall:
    round: int
    clue_id: str
    tool: str
    query: str
    hits: list[str]
    ms: float

    def public(self) -> dict:
        return {"round": self.round, "clue_id": self.clue_id, "tool": self.tool, "query": self.query, "hits": self.hits,
                "ms": round(self.ms, 1)}


@dataclass
class SearchState:
    question: str
    clues: list[Clue]
    round: int = 0
    seen: dict[int, set[str]] = field(default_factory=dict)  # chunk idx -> tools that found it
    support: dict[int, dict[str, float]] = field(default_factory=dict)  # chunk idx -> clue id -> score
    calls: list[ToolCall] = field(default_factory=list)
    history: dict[str, list[str]] = field(default_factory=dict)  # clue id -> tools already tried
    best: dict[str, float] = field(default_factory=dict)  # clue id -> best coverage (single passage or a pair)
    pairs: dict[str, tuple[int, int] | None] = field(default_factory=dict)  # clue id -> the pair that covers it
    verdict: str = "searching"  # searching | sufficient | partial | insufficient
    t0: float = field(default_factory=time.perf_counter)

    @property
    def tool_calls(self) -> int:
        return len(self.calls)


def _level(score: float) -> str:
    return "covered" if score >= COVERED else "partial" if score >= PARTIAL else "none"


class AgentSearch:
    def __init__(self, runtime: Any, embedder: Any, reranker: Any = None, *, max_rounds: int = MAX_ROUNDS,
                 max_tool_calls: int = MAX_TOOL_CALLS, evidence_cap: int = EVIDENCE_CAP):
        self.runtime = runtime
        self.chunks = runtime.chunks
        self.retriever = runtime.retriever
        self.embedder = embedder
        self.reranker = reranker
        self.stats = corpus_stats(runtime, embedder)
        self.max_rounds = max_rounds
        self.max_tool_calls = max_tool_calls
        self.evidence_cap = evidence_cap
        self._idx = {c.chunk_id: i for i, c in enumerate(self.chunks)}

    # ---- coverage --------------------------------------------------------------------------------------------
    def _idf(self, t: str) -> float:
        # A word the corpus never uses ("dog", "tuna") is the strongest sign the documents do not cover the clue.
        return self.stats.idf.get(t, 2 * self.stats.max_idf)

    def _penalty(self, clue: Clue, stems: frozenset[str], text: str) -> float:
        """Multiplier for passages that miss what the clue pins down: a year or code it names verbatim, or the
        named thing it is about. Applied to the whole score, so semantic similarity cannot paper over it."""
        mult = 1.0
        if clue.literals and not all(lit.lower() in text for lit in clue.literals):
            mult *= 0.4  # e.g. the clue asks about 2023 and the passage is about 2025
        if clue.anchors and not any(all(stem(w) in stems for w in content_tokens(a)) for a in clue.anchors):
            mult *= 0.6  # the passage is about another vendor, sauce or programme
        return mult

    def _lexical(self, clue: Clue, stems: frozenset[str]) -> float:
        total = sum(self._idf(t) for t in clue.tokens) or 1.0
        return sum(self._idf(t) for t in clue.tokens if t in stems) / total

    def support(self, clue: Clue, idx: int, clue_vec: np.ndarray | None = None) -> float:
        """How well passage `idx` backs `clue`, in [0, 1]."""
        stems = self.stats.stems[idx]
        mult = self._penalty(clue, stems, self.chunks[idx].text.lower())
        lex = self._lexical(clue, stems)
        if clue_vec is None:
            return lex * mult
        if self.reranker is not None:
            sem = self.reranker.relevance(clue.query, [self.chunks[idx].text])[0]
            return (0.6 * lex + 0.4 * sem) * mult
        cos = float(self.stats.vecs[idx] @ clue_vec)
        dense = min(1.0, max(0.0, (cos - 0.55) / 0.3))
        return (0.8 * lex + 0.2 * dense) * mult

    def pair_support(self, clue: Clue, a: int, b: int) -> float:
        """Coverage of a clue by two passages together (a clause can join two facts: "bands x passengers")."""
        stems = self.stats.stems[a] | self.stats.stems[b]
        text = (self.chunks[a].text + "\n" + self.chunks[b].text).lower()
        return 0.9 * self._lexical(clue, stems) * self._penalty(clue, stems, text)  # a join is weaker evidence

    def _score_all(self, st: SearchState) -> None:
        vecs = self.embedder.embed([c.query for c in st.clues])
        for idx in st.seen:
            st.support[idx] = {c.id: round(self.support(c, idx, vecs[i]), 3) for i, c in enumerate(st.clues)}
        for c in st.clues:
            if c.status == "dropped":
                continue
            singles = sorted(st.support, key=lambda i: -st.support[i].get(c.id, 0.0))[:5]
            best = st.support[singles[0]].get(c.id, 0.0) if singles else 0.0
            pair = None
            for x in range(len(singles)):
                for y in range(x + 1, len(singles)):
                    if min(st.support[singles[x]].get(c.id, 0.0), st.support[singles[y]].get(c.id, 0.0)) < 0.2:
                        continue  # a join needs both halves to carry part of the clue
                    ps = self.pair_support(c, singles[x], singles[y])
                    if ps > best:
                        best, pair = ps, (singles[x], singles[y])
            st.pairs[c.id] = pair
            st.best[c.id] = round(best, 3)
            c.status = {"covered": "covered", "partial": "partial", "none": "uncovered"}[_level(best)]

    # ---- tools -----------------------------------------------------------------------------------------------
    def _exact(self, query: str, literals: list[str], k: int) -> list[int]:
        lex = self.retriever.bm25.search(query, max(k * 3, 10))
        lits = [x.lower() for x in literals]
        boosted = sorted(lex, key=lambda p: (-sum(lit in self.chunks[p[0]].text.lower() for lit in lits), -p[1]))
        return [i for i, _ in boosted[:k]]

    def _meaning(self, query: str, k: int) -> list[int]:
        v = self.embedder.embed([query])[0]
        return [i for i, _ in self.retriever.vector_index.search(v, k)]

    def _hybrid(self, query: str, k: int) -> list[int]:
        hits = self.retriever.retrieve(query, k, 10, "hybrid")
        return [self._idx[h.chunk.chunk_id] for h in hits]

    def _table(self, clue: Clue) -> list[int]:
        qstems = {stem(t) for t in content_tokens(clue.query)}
        hits = [r.chunk_idx for r in self.stats.rows if r.name_tokens and r.name_tokens <= qstems]
        return list(dict.fromkeys(hits))

    def table_rows(self, clue: Clue) -> list[str]:
        qstems = {stem(t) for t in content_tokens(clue.query)}
        return [r.line for r in self.stats.rows if r.name_tokens and r.name_tokens <= qstems]

    def _rerank(self, query: str, idxs: list[int]) -> list[int]:
        if self.reranker is None or len(idxs) < 2:
            return idxs
        scores = list(self.reranker.rerank(query, [self.chunks[i].text for i in idxs]))
        return [i for _, i in sorted(zip(scores, idxs, strict=True), key=lambda p: -p[0])]

    def _expand(self, clue: Clue, st: SearchState) -> str:
        """Query rewrite for an uncovered clue: pseudo-relevance feedback from the passage that came closest, plus
        the clue without the question's anchors (they can drag every search back to the same document)."""
        best = max(st.support, key=lambda i: st.support[i].get(clue.id, 0.0), default=None)
        extra: list[str] = []
        if best is not None:
            have = set(clue.tokens)
            words = [w for w in content_tokens(self.chunks[best].text) if stem(w) not in have]
            words = sorted(dict.fromkeys(words), key=lambda w: -self._idf(stem(w)))
            extra = words[:4]
        return " ".join([clue.text, *extra])

    def plan(self, clue: Clue, st: SearchState) -> list[tuple[str, str]]:
        tried = st.history.get(clue.id, [])
        literal = bool(clue.literals or clue.given or any(any(ch.isdigit() for ch in a) for a in clue.anchors))
        if st.round == 1:
            steps = [("exact_search" if literal else "hybrid_search", clue.query)]
            if self._table(clue):
                steps.append(("table_lookup", clue.query))
            return steps
        if st.round == 2:
            tool = "meaning_search" if "exact_search" in tried else "exact_search"
            return [(tool, self._expand(clue, st))]
        return [("hybrid_search", clue.text)]

    def _call(self, tool: str, query: str, clue: Clue, k: int) -> list[int]:
        if tool == "exact_search":
            return self._exact(query, clue.literals + clue.anchors, k)
        if tool == "meaning_search":
            return self._rerank(query, self._meaning(query, k + 2))[:k]
        if tool == "table_lookup":
            return self._table(clue)[:k]
        return self._rerank(query, self._hybrid(query, k + 2))[:k]

    # ---- loop ------------------------------------------------------------------------------------------------
    def start(self, question: str, clues: list[Clue] | None = None) -> SearchState:
        return SearchState(question, clues if clues is not None else extract_clues(question))

    def step(self, st: SearchState) -> list[tuple[str, dict]]:
        """Run one search round; returns the events it produced (tool_call..., candidates, sufficiency)."""
        st.round += 1
        events: list[tuple[str, dict]] = []
        k = PER_CALL_K + (st.round - 1)
        if st.round == 1:
            # The pipeline's own search on the whole question: the agent never starts with less than it.
            t0 = time.perf_counter()
            hits = self.retriever.retrieve(st.question, 4, 10, "hybrid", None, True)
            idxs = [self._idx[h.chunk.chunk_id] for h in hits]
            call = ToolCall(1, "all", "hybrid_search", st.question, [self.chunks[i].chunk_id for i in idxs],
                            (time.perf_counter() - t0) * 1000)
            st.calls.append(call)
            for i in idxs:
                st.seen.setdefault(i, set()).add("hybrid_search")
            events.append(("tool_call", call.public()))
        targets = [c for c in st.clues if c.status in ("uncovered", "partial")]
        for clue in targets:
            for tool, query in self.plan(clue, st):
                if st.tool_calls >= self.max_tool_calls:
                    break
                t0 = time.perf_counter()
                idxs = self._call(tool, query, clue, k)
                call = ToolCall(st.round, clue.id, tool, query, [self.chunks[i].chunk_id for i in idxs],
                                (time.perf_counter() - t0) * 1000)
                st.calls.append(call)
                st.history.setdefault(clue.id, []).append(tool)
                for i in idxs:
                    st.seen.setdefault(i, set()).add(tool)
                events.append(("tool_call", call.public()))
        self._score_all(st)
        events.append(("candidates", {"round": st.round, "candidates": self.candidates(st)}))
        st.verdict = self.sufficiency(st)
        events.append(("sufficiency", self.sufficiency_event(st)))
        return events

    def sufficiency(self, st: SearchState) -> str:
        high = [c for c in st.clues if c.confidence == "high"]
        if all(c.status == "covered" for c in high) and high:
            return "sufficient"
        exhausted = st.round >= self.max_rounds or st.tool_calls >= self.max_tool_calls
        if not exhausted:
            return "searching"
        for c in st.clues:  # a hedged detail nothing supports is dropped, not held against the answer
            if c.confidence == "low" and c.status == "uncovered":
                c.status = "dropped"
        live = [c for c in st.clues if c.status != "dropped"]
        if live and all(c.status == "covered" for c in live):
            return "sufficient"
        if any(c.status in ("covered", "partial") for c in live):
            return "partial"
        return "insufficient"

    def sufficiency_event(self, st: SearchState) -> dict:
        live = [c for c in st.clues if c.status != "dropped"]
        covered = sum(c.status == "covered" for c in live)
        return {
            "round": st.round,
            "verdict": st.verdict,
            "covered": covered,
            "partial": sum(c.status == "partial" for c in live),
            "total": len(live),
            "clues": [c.public() for c in st.clues],
            "missing": [c.text for c in live if c.status != "covered"],
            "confidence": round(covered / len(live), 3) if live else 0.0,
        }

    def candidates(self, st: SearchState, n: int = 8) -> list[dict]:
        ranked = sorted(st.support, key=lambda i: -sum(st.support[i].values()))[:n]
        out = []
        for rank, i in enumerate(ranked, start=1):
            c = self.chunks[i]
            out.append({
                "rank": rank, "chunk_id": c.chunk_id, "doc_id": c.doc_id, "doc_title": c.doc_title, "section": c.section,
                "score": round(sum(st.support[i].values()) / max(1, len(st.clues)), 3),
                "support": {cid: {"score": s, "level": _level(s)} for cid, s in st.support[i].items()},
                "tools": sorted(st.seen.get(i, ())),
            })
        return out

    def evidence(self, st: SearchState) -> list[tuple[int, list[str]]]:
        """Greedy set cover over the clues (a clue covered only by a pair brings both passages), then the best
        remaining passages that back some clue, up to the cap. Returns (chunk idx, ids of the clues it backs)."""
        live = [c for c in st.clues if c.status != "dropped"]
        base = [self._idx[cid] for cid in (st.calls[0].hits if st.calls and st.calls[0].clue_id == "all" else [])]
        chosen: list[int] = []
        for c in sorted(live, key=lambda c: -st.best.get(c.id, 0.0)):
            if any(st.support.get(i, {}).get(c.id, 0.0) >= COVERED for i in base):
                continue  # the pipeline's own passages already back this clue
            pair = st.pairs.get(c.id)
            if pair is not None:
                picks = list(pair)
            else:
                top = max(st.support, key=lambda i: st.support[i].get(c.id, 0.0), default=None)
                picks = [top] if top is not None and st.support[top].get(c.id, 0.0) >= PARTIAL else []
            for i in picks:
                if i not in chosen and len(chosen) < self.evidence_cap:
                    chosen.append(i)
        chosen = chosen[: max(0, self.evidence_cap - len(base))] + [i for i in base if i not in chosen]
        rest = sorted(
            (i for i in st.support if i not in chosen and max(st.support[i].values(), default=0) >= PARTIAL),
            key=lambda i: -sum(st.support[i].values()),
        )
        chosen += rest[: max(0, self.evidence_cap - len(chosen))]
        return [(i, [cid for cid, s in st.support[i].items() if s >= PARTIAL]) for i in chosen]

    def run(self, question: str, clues: list[Clue] | None = None) -> tuple[SearchState, list[tuple[str, dict]]]:
        """Whole loop, for evaluation. Returns the final state and every event."""
        st = self.start(question, clues)
        events: list[tuple[str, dict]] = [("clues", {"clues": [c.public() for c in st.clues], "source": "rules"})]
        while True:
            events.extend(self.step(st))
            if st.verdict != "searching":
                return st, events

    def budget(self, st: SearchState, tokens: int = 0) -> dict[str, Any]:
        return {
            "rounds": st.round, "max_rounds": self.max_rounds, "tool_calls": st.tool_calls,
            "max_tool_calls": self.max_tool_calls, "search_ms": round((time.perf_counter() - st.t0) * 1000, 1),
            "tokens": tokens,
        }
