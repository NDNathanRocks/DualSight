"""DualSight Agent: clue extraction, the evidence loop, the SSE contract and the evaluation gate."""
from types import SimpleNamespace

import pytest

from app.agent.clues import extract_clues, split_clauses
from app.agent.search import COVERED, AgentSearch
from app.eval.agent import answer_correct, is_refusal, label_problems, load_questions
from app.rag.corpus import load_chunks
from app.rag.hybrid import HybridRetriever
from app.rag.vector_index import LocalVectorIndex

from .conftest import REAL_EMBEDDER


# ---- clues -----------------------------------------------------------------------------------------------------
def test_clauses_split_on_questions_not_on_thousands_separators():
    parts = split_clauses("The fee is $10,000 a month. What credit is owed, and is it applied to the invoice total?")
    assert parts[0] == "The fee is $10,000 a month"
    assert len(parts) == 3


def test_user_figures_are_given_and_years_and_codes_are_literal():
    (c,) = extract_clues("What was the BC rent increase cap in 2023 under RTB-7 for $2,000 rent?")
    assert "2023" in c.literals and "RTB-7" in c.literals
    assert "$2,000" in c.given
    assert "2023" not in c.given  # a year is a constraint, not an input


def test_hedged_clue_is_low_confidence_and_thin_clauses_fold():
    clues = extract_clues("I think it was a 90s movie about a guy stuck in an airport. Is that right?")
    assert clues[0].confidence == "low"
    assert len(clues) == 1  # "Is that right" has no content of its own


def test_code_digits_are_not_user_figures():
    (c, *_) = extract_clues("During a P1 incident, can a manager change the schedule inside 7 days without consent?")
    assert c.given == ["7 days"]


# ---- search loop (offline, hashing embedder) ---------------------------------------------------------------------
@pytest.fixture(scope="module")
def runtime(settings, embedder):
    chunks = load_chunks(settings.corpus_dir / "b2b_sla")
    retriever = HybridRetriever(chunks, embedder, LocalVectorIndex(embedder.embed([c.text for c in chunks])))
    return SimpleNamespace(chunks=chunks, retriever=retriever)


def test_loop_respects_round_and_tool_caps(runtime, embedder):
    search = AgentSearch(runtime, embedder, max_rounds=2, max_tool_calls=3)
    st, events = search.run("Who approves a vendor that stores customer personal data, and what happens at offboarding?")
    assert st.round <= 2 and st.tool_calls <= 3
    assert st.verdict in ("sufficient", "partial", "insufficient")
    names = [e for e, _ in events]
    assert names[0] == "clues" and names[-1] == "sufficiency" and "candidates" in names


def test_agent_evidence_keeps_the_pipelines_passages(runtime, embedder):
    q = "Northwind billed our Enterprise Plan for Premium Support. Is that allowed, and what does our audit policy say?"
    search = AgentSearch(runtime, embedder)
    st, _ = search.run(q)
    evidence = {runtime.chunks[i].chunk_id for i, _ in search.evidence(st)}
    pipeline = {h.chunk.chunk_id for h in runtime.retriever.retrieve(q, 4, 10, "hybrid", None, True)}
    assert pipeline <= evidence
    assert len(evidence) <= search.evidence_cap


def test_a_topic_the_corpus_never_mentions_is_refused(runtime, embedder):
    st, _ = AgentSearch(runtime, embedder).run("How many weeks of paid parental leave does the company offer?")
    assert st.verdict in ("insufficient", "partial")
    assert all(c.status != "covered" for c in st.clues)


def test_literal_year_mismatch_caps_coverage(runtime, embedder):
    search = AgentSearch(runtime, embedder)
    (clue,) = extract_clues("Northwind uptime commitment in 2019")
    idx = next(i for i, c in enumerate(runtime.chunks) if c.chunk_id == "vendor_sla_northwind_cloud#0")
    assert search.support(clue, idx) < COVERED


# ---- evaluation set and scoring ---------------------------------------------------------------------------------
def test_eval_labels_are_valid_and_balanced(settings):
    qs = load_questions()
    chunks = {d: load_chunks(settings.corpus_dir / d) for d in {q.domain for q in qs}}
    assert label_problems(qs, chunks) == []
    assert sum(q.type == "multi_hop" for q in qs) >= 40
    assert sum(q.type == "unanswerable" for q in qs) >= 10


def test_answer_scoring():
    q = next(q for q in load_questions() if q.id == "t01")
    assert answer_correct(q, "Each passenger gets CAD $700, so $1,400 in total.", False)
    assert not answer_correct(q, "You get $700.", False)
    assert answer_correct(q, "Total: $1,400\u202fCAD", False)  # models emit narrow no-break spaces
    b03 = next(q for q in load_questions() if q.id == "b03")
    assert answer_correct(b03, "up to 12\u202fmonths' rent, filed within two\u202fyears", False)
    u = next(q for q in load_questions() if q.type == "unanswerable")
    assert answer_correct(u, "", is_refusal("The documents do not mention pet fees.", None))
    assert is_refusal("", {"kind": "faq", "confidence": 0.0})


# ---- SSE contract ------------------------------------------------------------------------------------------------
@pytest.mark.model
def test_agent_stream_contract(run_race):
    events = run_race("agent", "What does Northwind charge for Premium Support on the Enterprise Plan?", domain="b2b_sla")
    names = [e for e, _ in events]
    assert names[0] == "meta" and names[-1] == "done"
    for required in ("clues", "tool_call", "candidates", "sufficiency", "budget", "verdict"):
        assert required in names, required
    data = dict(events)
    assert all(d["side"] == "agent" for _, d in events)
    assert data["done"]["cache_hit"] is False
    assert data["sufficiency"]["verdict"] in ("sufficient", "partial", "insufficient", "searching")


@pytest.mark.model
def test_agent_refusal_costs_nothing(run_race):
    events = run_race("agent", "How many weeks of paid parental leave does the company offer?", domain="b2b_sla")
    done = dict(events)["done"]
    if done["refused"]:
        assert done["usage"]["prompt_tokens"] == 0 and done["usage"]["completion_tokens"] == 0
        assert "payload" not in [e for e, _ in events]  # no LLM call was made


@pytest.mark.model
def test_agent_never_writes_the_pipeline_cache(run_race):
    q = "What is the on-call stipend per week, and how many consecutive weeks may an engineer be on call?"
    run_race("agent", q, domain="b2b_sla", session_id="agentcache1")
    eng = run_race("engineered", q, domain="b2b_sla", session_id="agentcache1")
    assert dict(eng)["done"]["cache_hit"] is False


@pytest.mark.model
@pytest.mark.parametrize("domain", ["travel_appr", "bc_tenancy_cra", "nutrition", "b2b_sla"])
def test_agent_passes_every_preset_in_demo_mode(run_race, domain):
    from app import domains as dom

    for p in dom.get_domain(domain).presets:
        events = run_race("agent", p.query, preset_id=p.id, domain=domain)
        assert dict(events)["verdict"]["correct"], p.id


# ---- evaluation gate (CI) ----------------------------------------------------------------------------------------
@pytest.mark.model
def test_agent_beats_pipeline_on_multi_hop_evidence(e2e_settings):
    from app.domains import build_domains
    from app.eval.agent import offline_summary, run_offline

    runtimes = build_domains(e2e_settings, REAL_EMBEDDER, warm=False)
    s = offline_summary(run_offline(runtimes, REAL_EMBEDDER, load_questions()))
    a, p = s["agent"], s["pipeline"]
    assert a["full"] >= p["full"] + 0.05, (a["full"], p["full"])  # measured: 0.85 vs 0.75
    assert a["recall"] >= p["recall"]
    assert s["full_diff_ci"][1] >= 0.0  # the CI lower bound never goes negative
    assert a["wrong_refusal"] <= 0.05  # refusing an answerable question is the costly error
    assert a["gap_flagged"] >= 0.5
    assert a["tokens_median"] <= 1.5 * p["tokens_median"]
