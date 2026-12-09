"""DualSight Agent: a LangGraph subgraph that reuses the pipeline's router, generator, critic and validator.

    router -> clues -> search (1-3 rounds) --sufficient/partial--> evidence -> generator -> critic -> validator
                                           --insufficient--------> refuse (no LLM call, $0)

Every step streams as SSE: `clues`, `tool_call`, `candidates` (ranked passages with per-clue coverage),
`sufficiency`, `evidence`, `budget`, then the pipeline's own `payload`/`token`/`node_*`/`card`/`eval` events.
"""
import asyncio
from collections.abc import AsyncIterator
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agent.rerank import get_reranker
from app.agent.search import AgentSearch, SearchState
from app.cost import make_usage
from app.deps import AppContext
from app.llm.gateway import RaceRun
from app.pipeline.graph import _model_label
from app.pipeline.naive import meta_fields
from app.pipeline.nodes import Nodes, State
from app.pipeline.setup import RaceSetup, make_setup, verdict_dict
from app.pipeline.streaming import Emit, EventPump
from app.schemas import CacheLookup, CriticVerdict, FaqCard, RaceRequest, RetrievedChunk, TriadScores
from app.sse import Emitter


class AgentState(State, total=False):
    search: SearchState
    verdict: str
    notes: list[str]
    refused: bool
    evidence_map: dict[str, list[str]]


def make_search(ctx: AppContext, domain: str) -> AgentSearch:
    s = ctx.settings
    return AgentSearch(
        ctx.runtime(domain), ctx.embedder, get_reranker(s.agent_reranker), max_rounds=s.agent_max_rounds,
        max_tool_calls=s.agent_max_tool_calls, evidence_cap=s.agent_evidence_cap,
    )


class AgentNodes:
    def __init__(self, setup: RaceSetup, emit: Emit, search: AgentSearch):
        self.setup, self.emit, self.search = setup, emit, search

    async def clues(self, state: AgentState) -> dict[str, Any]:
        st = self.search.start(state["sanitized"])
        await self.emit("clues", clues=[c.public() for c in st.clues], source="rules")
        # The agent never reads or writes the semantic cache: every answer is re-derived from evidence.
        return {"search": st, "cache": CacheLookup(hit=False, backend="memory")}

    async def search_round(self, state: AgentState) -> dict[str, Any]:
        st = state["search"]
        events = await asyncio.to_thread(self.search.step, st)
        for name, payload in events:
            await self.emit(name, **payload)
        await self.emit("budget", **self.search.budget(st))
        return {"search": st, "verdict": st.verdict}

    async def evidence(self, state: AgentState) -> dict[str, Any]:
        st = state["search"]
        picked = self.search.evidence(st)
        chunks: list[RetrievedChunk] = []
        backs: dict[str, list[str]] = {}
        for rank, (i, clue_ids) in enumerate(picked, start=1):
            c = self.search.chunks[i]
            score = max(st.support[i].values(), default=0.0)
            chunks.append(RetrievedChunk(
                chunk_id=c.chunk_id, doc_id=c.doc_id, doc_title=c.doc_title, section=c.section, text=c.text,
                rrf_score=round(score, 4), rank=rank,
            ))
            backs[c.chunk_id] = clue_ids
        notes: list[str] = []
        if st.verdict == "partial":
            missing = [c.text for c in st.clues if c.status in ("partial", "uncovered")]
            notes.append(
                "These parts of the question are not fully backed by the passages: " + "; ".join(missing)
                + ". Answer only what the passages support, and say plainly what they do not cover."
            )
        dropped = [c.text for c in st.clues if c.status == "dropped"]
        if dropped:
            notes.append("Nothing in the documents matches these remembered details, so ignore them: " + "; ".join(dropped))
        await self.emit("evidence", chunks=[c.model_dump() for c in chunks], backs=backs, verdict=st.verdict)
        return {"chunks": chunks, "notes": notes, "evidence_map": backs}

    async def refuse(self, state: AgentState) -> dict[str, Any]:
        """Nothing backs any clue: say so, at zero token cost, instead of letting the model guess."""
        st = state["search"]
        closest = self.search.candidates(st, 1)
        answer = "I couldn't find enough evidence in these documents to answer this."
        if closest:
            answer += f" The closest passage ({closest[0]['doc_title']}, {closest[0]['section']}) doesn't answer it."
        card = FaqCard(answer=answer, citations=[], confidence=0.0)
        payload = card.model_dump(mode="json")
        await self.emit("card", card=payload, raw_json=card.model_dump_json(indent=2), sources=[])
        triad = TriadScores(faithfulness=1.0, context_relevance=0.0, schema_validity=1.0)
        await self.emit("eval", **triad.model_dump())
        return {
            "card": payload, "refused": True, "triad": triad, "chunks": [],
            "critic": CriticVerdict(passed=True, faithfulness=1.0, flagged_claims=[]),
        }


def build_agent_graph(setup: RaceSetup, emit: Emit, search: AgentSearch):
    n = Nodes(setup, emit, store_cache=False, side="agent")
    a = AgentNodes(setup, emit, search)
    g = StateGraph(AgentState)
    g.add_node("router", n.router)
    g.add_node("clues", a.clues)
    g.add_node("search", a.search_round)
    g.add_node("evidence", a.evidence)
    g.add_node("refuse", a.refuse)
    g.add_node("generator", n.generator)
    g.add_node("critic", n.critic)
    g.add_node("validator", n.validator)

    g.add_edge(START, "router")
    g.add_edge("router", "clues")
    g.add_edge("clues", "search")
    g.add_conditional_edges(
        "search",
        lambda s: "search" if s["verdict"] == "searching" else "refuse" if s["verdict"] == "insufficient" else "evidence",
    )
    g.add_edge("evidence", "generator")
    g.add_edge("generator", "critic")
    g.add_conditional_edges("critic", lambda s: "generator" if s["critic"].retry_requested else "validator")
    g.add_edge("validator", END)
    g.add_edge("refuse", END)
    return g.compile()


async def run_agent(
    ctx: AppContext, req: RaceRequest, em: Emitter, run: RaceRun | None = None
) -> AsyncIterator[dict[str, Any]]:
    s = ctx.settings
    run = run or ctx.llm.run_for(req.race_id, "anon", req.force_demo)
    setup = make_setup(ctx, req, run)
    yield em.event("meta", **meta_fields(setup, _model_label(setup)))
    yield em.event("race_state", degraded=run.degraded, reason=run.degraded_reason, provider=run.provider)
    if run.degraded:
        run.take_notification("agent")

    search = await asyncio.to_thread(make_search, ctx, req.domain)
    pump = EventPump(em)
    graph = build_agent_graph(setup, pump.emit, search)
    async for event in pump.run(graph.ainvoke({})):
        yield event
    final: AgentState = pump.result
    router = final["router"]
    sources = final.get("usage_sources", [])
    usage = make_usage(
        final.get("prompt_tokens", 0), final.get("completion_tokens", 0), router.tier, s.enterprise_usd_per_million,
        "provider" if sources and all(x == "provider" for x in sources) else "estimate", s.cost_ratio_8b,
    )
    yield em.event("budget", **search.budget(final["search"], usage.prompt_tokens + usage.completion_tokens))

    card = final.get("card")
    verdict = verdict_dict(card if card is not None else final.get("draft", ""), setup.expected)
    if not verdict["key_applies"]:
        verdict["correct"] = bool(card is not None and final["critic"].passed)
    yield em.event("verdict", **verdict)
    if run.degraded and run.take_notification("agent"):
        yield em.event("race_state", degraded=True, reason=run.degraded_reason, provider=run.provider)
    live = run.mode == "live" and not run.degraded and not final.get("fallback_reason")
    yield em.event(
        "done",
        total_ms=em.ms(),
        usage=usage.model_dump(),
        cache_hit=False,
        hallucination_prevented=bool(final.get("grounding_flagged")),
        mode="live" if live else "demo",
        degraded=run.degraded,
        refused=bool(final.get("refused")),
        evidence_verdict=final.get("verdict"),
    )
