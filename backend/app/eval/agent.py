"""Agent evaluation: chatbot vs. pipeline vs. agent on multi-hop and unanswerable questions.

    python -m app.eval.agent [--out ../docs/agent-eval.md]            offline: evidence + gap detection (CI-enforced)
    python -m app.eval.agent --live [--limit N] [--domains a,b]       live: real answers through Groq (needs a key)

Offline, no LLM is called: it measures what each contender would put in front of the model. Evidence recall is the
share of a question's labelled facts present in that context; "full evidence" means all of them. For unanswerable
questions it measures whether the agent's deterministic evidence check flags the gap (and whether it refuses
outright, at zero token cost). Travel and tenancy are the development domains (thresholds were chosen looking at
them); nutrition and B2B are held out, and reported separately.

Live, every question is raced through the real SSE runners (same code as the website) and scored: correctness
(answer strings), honest refusal on unanswerable questions, unsupported figures shipped, tokens, cost and latency.
Raw results go to docs/agent-eval/<date>-live.jsonl; the report summarises every live log it finds there.
"""
import argparse
import asyncio
import datetime as dt
import json
import random
import re
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import BACKEND_DIR

QA_PATH = BACKEND_DIR / "data" / "eval" / "agent_qa.json"
LIVE_DIR = BACKEND_DIR.parent / "docs" / "agent-eval"
DEV_DOMAINS = ("travel_appr", "bc_tenancy_cra")
CONTENDERS = ("chatbot", "pipeline", "agent")
_REFUSAL = re.compile(
    r"(not enough evidence|couldn't find|could not find|cannot find|can't find|does(?: not|n't) (?:contain|say|mention|"
    r"specify|state|provide|include|cover|list)|do(?: not|n't) (?:contain|say|mention|specify|state|provide|include|"
    r"cover|list)|no information|not (?:specified|stated|mentioned|provided|covered|included|available) in|"
    r"isn't (?:covered|in|mentioned|specified|stated)|is not (?:covered|mentioned|specified|stated)"
    r"|unable to (?:find|determine|answer)"
    r"|no (?:mention|details?|data) (?:of|on|about))",
    re.I,
)


@dataclass(frozen=True)
class Question:
    id: str
    domain: str
    type: str  # multi_hop | unanswerable
    query: str
    evidence: tuple[tuple[str, ...], ...]
    answer: tuple[tuple[str, ...], ...]
    kind: str = ""

    @property
    def answerable(self) -> bool:
        return self.type != "unanswerable"

    @property
    def split(self) -> str:
        return "dev" if self.domain in DEV_DOMAINS else "held-out"


def _alts(s: str) -> tuple[str, ...]:
    return tuple(a.strip() for a in s.split(" || "))


def load_questions(path: Path = QA_PATH) -> list[Question]:
    raw = json.loads(path.read_text(encoding="utf-8"))["questions"]
    return [
        Question(q["id"], q["domain"], q["type"], q["query"], tuple(_alts(f) for f in q.get("evidence", [])),
                 tuple(_alts(a) for a in q.get("answer", [])), q.get("kind", ""))
        for q in raw
    ]


def label_problems(questions: list[Question], chunks_by_domain: dict[str, list]) -> list[str]:
    """Evidence facts that are in no chunk, and multi-hop questions whose facts all sit in one chunk."""
    out = []
    for q in questions:
        if not q.answerable:
            continue
        homes: set[str] = set()
        for fact in q.evidence:
            where = {c.chunk_id for c in chunks_by_domain[q.domain] if any(a in c.text for a in fact)}
            if not where:
                out.append(f"{q.id}: fact not in corpus: {fact[0]}")
            homes |= where
        if len(homes) < 2:
            out.append(f"{q.id}: all facts in one chunk, not multi-hop")
    return out


def recall(q: Question, texts: list[str]) -> float:
    return sum(any(a in t for a in fact for t in texts) for fact in q.evidence) / len(q.evidence)


def _tokens(texts: list[str]) -> int:
    return sum(max(1, round(len(t) / 4)) for t in texts)


# ---- offline ---------------------------------------------------------------------------------------------------
def run_offline(runtimes: dict, embedder: Any, questions: list[Question], reranker: Any = None) -> list[dict]:
    from app.agent.search import AgentSearch

    rows = []
    for q in questions:
        rt = runtimes[q.domain]
        pipe = [h.chunk.text for h in rt.retriever.retrieve(q.query, 4, 10, "hybrid", None, True)]
        search = AgentSearch(rt, embedder, reranker)
        t0 = time.perf_counter()
        st, _ = search.run(q.query)
        evidence = [rt.chunks[i].text for i, _ in search.evidence(st)]
        ms = (time.perf_counter() - t0) * 1000
        rows.append({
            "id": q.id, "domain": q.domain, "split": q.split, "type": q.type, "kind": q.kind,
            "chatbot": {"recall": 1.0 if q.answerable else None, "tokens": rt.spec.kb_tokens},
            "pipeline": {"recall": recall(q, pipe) if q.answerable else None, "tokens": _tokens(pipe)},
            "agent": {
                "recall": recall(q, evidence) if q.answerable else None, "tokens": _tokens(evidence),
                "verdict": st.verdict, "rounds": st.round, "tool_calls": st.tool_calls, "search_ms": round(ms, 1),
            },
        })
    return rows


def paired_bootstrap(a: list[float], b: list[float], iters: int = 5000, seed: int = 0) -> tuple[float, float, float]:
    rng = random.Random(seed)
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(iters))
    return sum(diffs) / n, means[int(0.025 * iters)], means[int(0.975 * iters)]


def offline_summary(rows: list[dict]) -> dict[str, Any]:
    ans = [r for r in rows if r["type"] != "unanswerable"]
    un = [r for r in rows if r["type"] == "unanswerable"]
    out: dict[str, Any] = {"n_answerable": len(ans), "n_unanswerable": len(un)}
    for c in CONTENDERS:
        rec = [r[c]["recall"] for r in ans]
        out[c] = {
            "recall": sum(rec) / len(rec) if rec else 0.0,
            "full": sum(x == 1.0 for x in rec) / len(rec) if rec else 0.0,
            "tokens_median": statistics.median(r[c]["tokens"] for r in rows),
        }
    a = out["agent"]
    a["false_flag"] = sum(r["agent"]["verdict"] != "sufficient" for r in ans) / max(1, len(ans))
    a["wrong_refusal"] = sum(r["agent"]["verdict"] == "insufficient" for r in ans) / max(1, len(ans))
    a["gap_flagged"] = sum(r["agent"]["verdict"] != "sufficient" for r in un) / max(1, len(un))
    a["refused"] = sum(r["agent"]["verdict"] == "insufficient" for r in un) / max(1, len(un))
    for kind in ("absent", "near_miss"):
        sub = [r for r in un if r["kind"] == kind]
        a[f"gap_flagged_{kind}"] = sum(r["agent"]["verdict"] != "sufficient" for r in sub) / max(1, len(sub))
    a["rounds_mean"] = statistics.mean(r["agent"]["rounds"] for r in rows)
    a["tool_calls_mean"] = statistics.mean(r["agent"]["tool_calls"] for r in rows)
    a["search_ms_median"] = statistics.median(r["agent"]["search_ms"] for r in rows)
    if ans:
        full_a = [float(r["agent"]["recall"] == 1.0) for r in ans]
        full_p = [float(r["pipeline"]["recall"] == 1.0) for r in ans]
        out["full_diff_ci"] = paired_bootstrap(full_a, full_p)
        out["recall_diff_ci"] = paired_bootstrap(
            [r["agent"]["recall"] for r in ans], [r["pipeline"]["recall"] for r in ans]
        )
    return out


def _ids(rows: list[dict]) -> str:
    return ", ".join(f"`{r['id']}`" for r in rows) or "none"


def offline_report(rows_by_mode: dict[str, list[dict]]) -> str:
    lines: list[str] = []
    for mode, rows in rows_by_mode.items():
        lines += [f"### Agent coverage check: {mode}", ""]
        lines += [
            "| Split | n | Evidence recall: pipeline | agent | Full evidence: pipeline | agent "
            "| Agent - pipeline, full evidence (95% CI) |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for split in ("dev", "held-out", "all"):
            sub = [r for r in rows if split == "all" or r["split"] == split]
            s = offline_summary(sub)
            m, lo, hi = s.get("full_diff_ci", (0, 0, 0))
            lines.append(
                f"| {split} | {s['n_answerable']} | {s['pipeline']['recall']:.2f} | **{s['agent']['recall']:.2f}** | "
                f"{s['pipeline']['full']:.2f} | **{s['agent']['full']:.2f}** | {m:+.2f} [{lo:+.2f}, {hi:+.2f}] |"
            )
        s = offline_summary(rows)
        a = s["agent"]
        lines += [
            "",
            "| Evidence check (agent only) | dev | held-out | all |",
            "|---|---:|---:|---:|",
        ]
        per = {sp: offline_summary([r for r in rows if r["split"] == sp])["agent"] for sp in ("dev", "held-out")}
        for key, label in (
            ("gap_flagged", "Unanswerable: gap flagged (answer labelled or refused)"),
            ("gap_flagged_absent", "  - topic absent from the corpus"),
            ("gap_flagged_near_miss", "  - near miss (other year, vendor, column)"),
            ("refused", "Unanswerable: refused before any LLM call ($0)"),
            ("false_flag", "Answerable: flagged as incomplete (still answered, labelled)"),
            ("wrong_refusal", "Answerable: wrongly refused"),
        ):
            lines.append(f"| {label} | {per['dev'][key]:.2f} | {per['held-out'][key]:.2f} | {a[key]:.2f} |")
        worse = [r for r in rows if r["type"] != "unanswerable" and r["agent"]["recall"] < r["pipeline"]["recall"]]
        better = [r for r in rows if r["type"] != "unanswerable" and r["agent"]["recall"] > r["pipeline"]["recall"]]
        missed = [r for r in rows if r["type"] == "unanswerable" and r["agent"]["verdict"] == "sufficient"]
        lines += [
            "",
            f"Agent has more of the evidence than the pipeline: {_ids(better)}. Less: {_ids(worse)}. "
            f"Unanswerable questions it judged answerable: {_ids(missed)}.",
            "",
            f"Context sent to the model (median tokens): chatbot {s['chatbot']['tokens_median']:.0f}, pipeline "
            f"{s['pipeline']['tokens_median']:.0f}, agent {s['agent']['tokens_median']:.0f}. Agent search: "
            f"{a['rounds_mean']:.1f} rounds and {a['tool_calls_mean']:.1f} tool calls on average, median "
            f"{a['search_ms_median']:.0f} ms of CPU search per question, no LLM tokens.",
            "",
        ]
    return "\n".join(lines)


# ---- live ------------------------------------------------------------------------------------------------------
def _norm(text: str) -> str:
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)  # JSON-escaped card text
    t = re.sub(r"[\u00a0\u2007\u202f\u2009\u2011]", lambda m: "-" if m.group(0) == "\u2011" else " ", text.lower())
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return t.replace("$", "").replace("’", "'")


def answer_correct(q: Question, text: str, refused: bool) -> bool:
    if not q.answerable:
        return refused
    if refused and not q.answer:
        return False
    t = _norm(text)
    return all(any(_norm(a) in t for a in alts) for alts in q.answer)


def is_refusal(text: str, card: dict | None) -> bool:
    if card and card.get("kind") == "faq" and float(card.get("confidence", 1)) == 0.0:
        return True
    return bool(_REFUSAL.search(text))


async def _race_one(ctx: Any, q: Question, race_id: str) -> dict[str, Any]:
    from app.agent.graph import run_agent
    from app.pipeline.graph import run_engineered
    from app.pipeline.naive import run_naive
    from app.schemas import RaceRequest
    from app.sse import Emitter

    req = RaceRequest(query=q.query, domain=q.domain, model_mode="70b", race_id=race_id, session_id=f"eval{race_id[:8]}")
    run = ctx.llm.run_for(race_id, "eval")

    async def collect(name: str, runner) -> dict[str, Any]:
        events: list[tuple[str, dict]] = []
        async for e in runner(ctx, req, Emitter(name), run):
            events.append((e["event"], e["data"]))
        return {"events": events}

    names = {"chatbot": run_naive, "pipeline": run_engineered, "agent": run_agent}
    results = await asyncio.gather(*(collect(n, r) for n, r in names.items()))
    out: dict[str, Any] = {"id": q.id, "domain": q.domain, "type": q.type, "kind": q.kind, "split": q.split}
    for name, res in zip(names, results, strict=True):
        ev = res["events"]
        done = next((d for e, d in reversed(ev) if e == "done"), {})
        card = next((d["card"] for e, d in reversed(ev) if e == "card"), None)
        streamed = "".join(d["text"] if not d.get("reset") else "" for e, d in ev if e == "token")
        text = json.dumps(card, ensure_ascii=False) if card else streamed
        if name == "chatbot":
            text = ""
            for e, d in ev:
                if e == "token":
                    text = d["text"] if d.get("reset") else text + d["text"]
            naive = next((d for e, d in ev if e == "naive_analysis"), {})
            unsupported = len(naive.get("ungrounded_claims", []))
        else:
            critics = [d for e, d in ev if e == "node_end" and d.get("node") == "critic" and d.get("status") != "skipped"]
            last = critics[-1]["data"] if critics else {}
            unsupported = len([f for f in last.get("flagged_claims", []) if not f.startswith("Schema")]) if card else 0
        refused = is_refusal(text, card) or bool(done.get("refused"))
        out[name] = {
            "correct": answer_correct(q, text, refused), "refused": refused, "unsupported": unsupported,
            "tokens": done.get("usage", {}).get("prompt_tokens", 0) + done.get("usage", {}).get("completion_tokens", 0),
            "cost_usd": done.get("usage", {}).get("cost_usd", 0.0), "ms": done.get("total_ms"),
            "mode": done.get("mode"), "evidence_verdict": done.get("evidence_verdict"), "answer": text[:1500],
        }
    out["degraded"] = run.degraded or any(out[n]["mode"] != "live" for n in names)
    return out


async def run_live(questions: list[Question], log_path: Path, pause_s: float) -> None:
    from app.config import Settings
    from app.deps import build_context

    s = Settings(rate_limit_live_per_min=10_000, groq_retry_budget_s=120.0)
    if not s.groq_api_key:
        raise SystemExit("--live needs GROQ_API_KEY (backend/.env)")
    ctx = await asyncio.to_thread(build_context, s)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        for i, q in enumerate(questions, start=1):
            rec = await _race_one(ctx, q, f"agentevl{i:03d}{random.randrange(16**6):06x}")
            rec["model"] = s.groq_heavy_model
            f.write(json.dumps(rec) + "\n")
            f.flush()
            marks = " ".join(f"{n}={'Y' if rec[n]['correct'] else 'n'}" for n in CONTENDERS)
            print(f"[{i}/{len(questions)}] {q.id} {marks}{' (degraded, excluded)' if rec['degraded'] else ''}", flush=True)
            await asyncio.sleep(pause_s)


def _p90(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.9 * (len(xs) - 1))))] if xs else 0.0


def rescore(records: list[dict]) -> list[dict]:
    """Re-apply the current scorer to stored answers, so scorer fixes don't need a re-run. The latest live result
    per question wins; degraded runs are dropped."""
    qs = {q.id: q for q in load_questions()}
    latest: dict[str, dict] = {}
    for r in records:
        if r.get("degraded") or r["id"] not in qs:
            continue
        for c in CONTENDERS:
            r[c]["correct"] = answer_correct(qs[r["id"]], r[c]["answer"], r[c]["refused"])
        latest[r["id"]] = r
    return [latest[i] for i in qs if i in latest]


def live_report(records: list[dict]) -> str:
    recs = rescore(records)
    if not recs:
        return "No live results yet. Run `python -m app.eval.agent --live`.\n"
    model = recs[0].get("model", "?")
    ans = [r for r in recs if r["type"] != "unanswerable"]
    un = [r for r in recs if r["type"] == "unanswerable"]
    lines = [
        f"{len(recs)} questions raced live ({len(ans)} multi-hop, {len(un)} unanswerable), model `{model}` on every side;"
        f" runs where any call fell back to the simulator are excluded and were re-run.",
        "",
        "| Contender | Correct (multi-hop) | Honest refusal (unanswerable) | Unsupported figures shipped | Median tokens |"
        " Cost per correct answer | p90 latency, correct answers |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for c in CONTENDERS:
        right = [r for r in recs if r[c]["correct"]]
        cost = sum(r[c]["cost_usd"] for r in recs)
        lines.append(
            f"| {c} | {sum(r[c]['correct'] for r in ans)}/{len(ans)} | {sum(r[c]['correct'] for r in un)}/{len(un)} | "
            f"{sum(r[c]['unsupported'] for r in recs)} | {statistics.median(r[c]['tokens'] for r in recs):.0f} | "
            f"{'$%.4f' % (cost / len(right)) if right else 'n/a'} | "
            f"{_p90([r[c]['ms'] or 0 for r in right]) / 1000:.1f} s |"
        )
    losses = [r for r in ans if not r["agent"]["correct"] and (r["pipeline"]["correct"] or r["chatbot"]["correct"])]
    lines += ["", f"Questions the agent got wrong that another contender got right ({len(losses)}):", ""]
    lines += [f"- `{r['id']}` ({r['domain']})" for r in losses] or ["- none"]
    return "\n".join(lines) + "\n"


def main() -> None:
    from app.config import Settings
    from app.domains import build_domains
    from app.rag.embeddings import FastEmbedder

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="write the Markdown report here")
    ap.add_argument("--live", action="store_true", help="race every question through Groq (slow on a free key)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--domains", default="")
    ap.add_argument("--ids", default="", help="comma-separated question ids (e.g. to re-run degraded ones)")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between live questions")
    ap.add_argument("--reranker", default="Xenova/ms-marco-MiniLM-L-6-v2", help="cross-encoder for the second run")
    args = ap.parse_args()

    questions = load_questions()
    if args.domains:
        questions = [q for q in questions if q.domain in args.domains.split(",")]
    if args.ids:
        questions = [q for q in questions if q.id in args.ids.split(",")]
    if args.limit:
        questions = questions[: args.limit]
    if args.live:
        log = LIVE_DIR / f"{dt.date.today().isoformat()}-live.jsonl"
        asyncio.run(run_live(questions, log, args.pause))
        print(f"appended to {log}")

    settings = Settings(groq_api_key=None, redis_url=None, database_url=None)
    embedder = FastEmbedder(settings.embedding_model)
    runtimes = build_domains(settings, embedder, warm=False)
    problems = label_problems(questions, {d: rt.chunks for d, rt in runtimes.items()})
    if problems:
        raise SystemExit("broken labels:\n" + "\n".join(problems))
    from app.agent.rerank import get_reranker

    modes = {"rules only (shipped default)": run_offline(runtimes, embedder, questions)}
    if args.reranker:
        modes[f"with cross-encoder `{args.reranker}`"] = run_offline(runtimes, embedder, questions, get_reranker(args.reranker))
    text = offline_report(modes)
    live_logs = sorted(LIVE_DIR.glob("*-live.jsonl"))
    live = [json.loads(line) for p in live_logs for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    text += "\n## Live answers\n\n" + live_report(live)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
