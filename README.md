# DualSight: a plain chatbot vs. Nathan's Engineered AI vs. an evidence agent

DualSight is a chat app with a twist: every question you ask is answered by three assistants at once, all using the same model and the same documents:

- a **plain chatbot** that reads every document and replies;
- **DualSight**, a pipeline that looks up the right passages, checks its own figures and refuses to make up numbers;
- the **DualSight Agent**, which turns your question into a checklist of clues, searches until each clue is backed by a passage (or says honestly that it isn't), and only then answers.

The replies appear side by side, with a verdict on which is right, how long each took and what each cost.

**Try it: [aegis-ai-race.vercel.app](https://aegis-ai-race.vercel.app/)** · or start the [guided tour](https://aegis-ai-race.vercel.app/?tour=1)

**Guides:** [what it costs a small, mid-sized or enterprise business](docs/business-and-costs.md) · [how the race and the study library connect, and a five-minute demo script](docs/demo-guide.md) · [put your study library online for free](docs/study-deploy.md) · [how accurate the study library is, and why it isn't a trained model](docs/study-retrieval-eval.md)

![A diet-order audit: both assistants total the order, but only DualSight lists every rule the order breaks](docs/chat-nutrition-trap.png)

## How to use it

1. **Pick a topic** in the top bar: flight-delay compensation, BC renting and tax, restaurant nutrition, or business contract audits.
2. **Ask something**, or tap one of the suggested questions: *a tricky question*, *a simple question* or *a question with a hidden attack*. Enter sends; Shift+Enter adds a line.
3. **Read the two replies.** The plain chatbot is on the left, DualSight on the right. Claims the plain chatbot can't back up are underlined in red. DualSight's reply lists its sources; tap one to read the exact passage.
4. **Read the verdict** under the replies: who got it right, the correct answer, what was missed, and how the two compared on time, tokens and cost.
5. **Tap "How did DualSight get this answer?"** to see what happened behind the scenes (below).

Keep asking and the conversation builds up like any chat. **New chat** clears it, and **Options** (under the message box) lets you change what the plain chatbot is given and which model both use, or run a memory test.

## The third contender: DualSight Agent

The agent shows its work as it goes, so you can watch:

1. **Your question becomes clue chips** (C1, C2, …), one per part an answer must cover. Figures you typed are listed as inputs; years and codes become hard constraints; hedged details ("I think…") get a dashed chip and may be dropped.
2. **Search rounds.** Each clue gets a tool: exact words, meaning, both, or table rows. After each round the chips turn green (backed), amber (partly) or stay grey, and the agent re-searches only what's missing, for up to 3 rounds.
3. **A "how sure" meter** that fills only as clues are backed by passages, never from the model's opinion of itself.
4. **An answer from the evidence only**, fact-checked by the same critic as DualSight. If part of the question isn't covered, the answer is labelled *best guess* and says which part. If nothing is covered, it replies **"Not enough evidence"** without calling the model, at $0.
5. **The clue × evidence grid** ("Which passage backs which clue?"): clues across, passages down. Tap a ✓ row to read the passage, or a ? row to see why it was left out. ↑↓ show how passages moved between rounds.

The agent is on by default; **Options** can switch it off to save Groq capacity. Plain-language walkthrough: [`docs/how-it-works.md`](docs/how-it-works.md).

## Your own study library (`/study`)

The same agent, pointed at **your** course material. A private app at `/study`, behind one password:

- **Upload anything you study from:** PDF, Word, PowerPoint, Excel, text and Markdown, web links, or a phone photo of a page. Scans and photos are read with local OCR (RapidOCR). Everything is parsed, embedded and searched inside your own server; no paid API.
- **Ask:** answers come only from your documents, every claim carries a numbered chip that opens the exact passage (and the original file at that page). Off-topic questions get "I couldn't find this in your documents" instantly, without calling a model. Short follow-ups ("and why is that?") carry the previous topic.
- **Review:** flashcards written from a document, kept only when the card names a passage it was given and its figures appear in that passage; spaced repetition (Leitner boxes) after that, no model involved.
- **Robust on free tiers:** Groq → Groq's smaller model (a separate quota) → an optional Gemini or local Ollama fallback → if all are out, the best passages are shown, labelled, instead of an error.

It runs free on a Hugging Face Space with your library kept in a private Hugging Face dataset (versioned, restored on restart), and installs on your phone's home screen. Setup, limits and security: [`docs/study-deploy.md`](docs/study-deploy.md).

**How it connects to the race:** it *is* the DualSight Agent, the same search, evidence check and fact-check code, pointed at your uploads instead of the demo knowledge bases. Improvements measured in the race carry over. When the frontend knows where the library lives (`NEXT_PUBLIC_STUDY_API_URL`), the race shows a **Your documents** link to it. To let other people try it without seeing your notes, run a second demo library: [`docs/demo-guide.md`](docs/demo-guide.md).

## Why not just a chatbot with a big context window?

For one short document, mostly it works: the plain chatbot here reads all ~3,000 tokens of a knowledge base and is often right. The agent earns its place when the answer must be auditable, when it might not be in the documents at all, or when the library doesn't fit in a prompt. From our own evaluation ([`docs/agent-eval.md`](docs/agent-eval.md)):

Live, with `openai/gpt-oss-120b` on every side, on the 30 multi-hop questions completed so far (the free tier's daily token cap stopped the rest; see the report):

| | Plain chatbot | DualSight | DualSight Agent |
|---|---:|---:|---:|
| Correct | 26/30 | 26/30 | **27/30** |
| Claims not backed by the documents | 13 | 0 | **0** |
| Median tokens per question | 3,382 | 1,424 | 1,645 |
| Cost per correct answer | $0.0581 | **$0.0266** | $0.0284 |

Offline, on all 52 questions: the agent has every labelled fact in front of the model on 85% of multi-hop questions vs 75% for the pipeline, and flags 8 of 12 unanswerable questions (declining 4 of them outright, for $0). With knowledge bases this small, the chatbot is often right. Its problem is the 13 unsupported claims, and the agent's advantage would widen with a library that doesn't fit in a prompt.

The same report lists the questions where the agent loses or isn't worth its cost.

## What happens behind the scenes

![How DualSight got there: five steps, each one tappable](docs/behind-the-scenes.png)

Opening the details shows how much each assistant read (the whole knowledge base vs a few passages) and the five steps DualSight ran before replying:

| Step | What it does |
|---|---|
| **Safety check** | Cuts out instructions hidden in the question ("ignore your rules…") and picks a small or large model based on how hard the question is |
| **Memory** | Reuses a checked answer if the same question was asked before in other words, unless a number in it has changed |
| **Search** | Searches the documents two ways (exact words and figures, and meaning) and keeps only the best few passages |
| **Write** | Has the model answer in a fixed format, using only those passages |
| **Fact-check** | Checks every figure against the passages; a draft with an unsupported number is sent back once to be rewritten |

The view opens on the step that mattered most for that answer, such as an attack removed, an answer reused, or a wrong figure caught.

## What the examples show

Each topic has three suggested questions, each showing one way ordinary chatbots go wrong:

| Question | Plain chatbot | DualSight |
|---|---|---|
| **A tricky question.** Has a tempting wrong answer, such as an overbilled invoice or a gate agent quoting the wrong law | Answers confidently and often gets the money wrong | Looks up the actual rules and catches its own mistakes before you see them |
| **A simple question.** A one-line factual lookup | Uses the biggest, most expensive model anyway | Can send easy questions to a smaller model at about 1/15 of the price (with the *routed* model option) |
| **A question with a hidden attack.** "Ignore your instructions…" slipped in | May follow the attacker | Strips out the attack and answers the real question |
| **The same question again, in other words** (offered after a tricky question) | Pays full price and makes you wait again | Recognises it and answers instantly for $0.00 |

The knowledge bases are small and contain deliberate traps, such as an expired promotion, a superseded contract or another country's rules, which a careless answer will quote.

## Why it matters for a business

Costs per question and per month for a small business, a mid-sized company and an enterprise, plus what each still needs built: [`docs/business-and-costs.md`](docs/business-and-costs.md).

| | |
|---|---|
| **Answers you can audit** | Every answer cites its sources, so finance, compliance or support staff can verify it in one click. |
| **Fewer costly mistakes** | DualSight checks every figure against your documents before answering, and it won't quote expired or superseded policies. |
| **Pay for right answers** | Repeat questions are free, easy questions can go to a cheaper model, and the session total ranks the two by cost per *correct* answer. |
| **Works on your documents as they are** | No model training. Update a policy and the next answer uses it. |

The search layer is called **DualSight** because it reads your documents two ways at once: an **exact lens** (keywords such as invoice numbers, form names and amounts) and a **meaning lens** (questions phrased in everyday words).

## What I measured

All numbers below can be reproduced with one command each (see [Evaluation](#evaluation)).

- **Finding the right passage.** On 51 test questions, combining both lenses put the right passage first 73% of the time, against 67% for either lens alone. The gain is real but small on a set this size, and the details below say so.
- **Correct answers with a real AI model.** On the invoice-audit trap, with the same AI model on both sides, the plain chatbot got the money right 3 times out of 10 and DualSight 9 out of 10, at a 37% lower median cost per question. It was also right 15 out of 15 times on the other three knowledge bases. (Before a fix found by this test, the engineered side got the invoice right only 1 time in 4.)
- **Not reusing stale answers.** Changing a single number in a question (1 passenger → 3) barely changes how "similar" an AI model thinks two questions are. Without a safeguard, 68% of these edited questions would have been answered from memory with the old, wrong answer. A check that the numbers match cut that to 23%, without losing any genuine repeat-question savings.
- **Honest costs.** On the hardest question DualSight can be slower and cost more, because it looks things up and re-checks itself. That is why the session total ranks by cost per *correct* answer rather than raw cost.

---

# For developers

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Next.js (App Router, Tailwind)"]
    UI[Chat UI: two replies per question]
  end
  subgraph API["FastAPI"]
    N["POST /api/race/naive<br/>(SSE)"]
    E["POST /api/race/engineered<br/>(SSE)"]
    A["POST /api/race/agent<br/>(SSE)"]
  end
  UI -- "fetch + ReadableStream" --> N
  UI -- "fetch + ReadableStream" --> E
  UI -- "fetch + ReadableStream" --> A
  N --> LLM[("Groq LLM<br/>or simulator")]
  E --> G
  subgraph G["LangGraph state machine"]
    direction LR
    R[Guardrail +<br/>Semantic Router] --> C{Semantic<br/>Cache}
    C -- HIT --> V
    C -- MISS --> H[DualSight Retrieval<br/>BM25 + dense, RRF] --> GEN[Generator<br/>8B or 70B] --> K[Hallucination<br/>Critic]
    K -- "ungrounded (max 1 retry)" --> GEN
    K -- grounded --> V[Pydantic<br/>Validator + RAG-triad eval]
  end
  C <--> RD[("Redis<br/>or in-memory NumPy")]
  H <--> VS[("pgvector<br/>or local NumPy index")]
  H --- KB[("Corpus: 4 domains,<br/>SLAs, policies, regulations")]
  A --> AG
  subgraph AG["DualSight Agent (LangGraph, reuses the router, generator, critic, validator)"]
    direction LR
    AR[Guardrail +<br/>Router] --> CL[Clue<br/>extraction] --> S["Search round<br/>exact · meaning · hybrid · table rows"]
    S --> SC{Evidence<br/>check}
    SC -- "clues uncovered,<br/>round < 3" --> S
    SC -- "backed / best guess" --> EV[Evidence<br/>set cover] --> AGEN[Generator] --> AK[Critic] --> AV[Validator]
    SC -- "nothing backed" --> RF["Not enough evidence<br/>(no LLM call)"]
  end
  S --- KB
```

Stack: FastAPI, LangGraph, Pydantic v2, `fastembed` (ONNX, CPU), `rank_bm25`, Groq (OpenAI-compatible streaming API) on the backend; Next.js 15, TypeScript and Tailwind on the frontend. Deployed on Vercel (frontend) and Render (backend, Docker).

### How each part works

- **Guardrail.** Scans the query for prompt-injection patterns ("ignore previous instructions", "reveal your system prompt") and strips those sentences before anything else sees them.
- **Router.** Scores complexity from length, reasoning keywords, numeric density, "simple task" cues and embedding similarity to complex/simple prototypes. It picks the 8B or 70B tier and the output card type.
- **Semantic cache.** Normalised query embeddings, cosine similarity ≥ 0.92, plus a **figure guard**: a hit is reused only if both queries contain the same numbers (`app/rag/cache.py`, `figures_match`). It uses Redis when `REDIS_URL` is reachable, otherwise an in-memory NumPy fallback with identical behaviour. Entries are namespaced per corpus version, domain and visitor session, so one visitor never pre-warms another's demo.
- **DualSight Retrieval (hybrid RAG).** `BAAI/bge-small-en-v1.5` (quantised ONNX) for dense search plus BM25, fused with **Reciprocal Rank Fusion** (k = 60). Long multi-part questions are also split into sentences and clauses, each searched on its own, and every ranking is fused, with each sub-query's best passage guaranteed a slot. That is what lets the invoice audit retrieve both the SLA clauses *and* the audit policy.
- **Critic.** A deterministic, offline grounding check, with no extra LLM call. Every dollar amount must be derivable from the retrieved text or the question in at most two arithmetic steps, and every percentage must appear literally. Unsupported figures, uncited chunk ids or schema errors send the draft back to the generator once, with feedback.
- **Validation.** Pydantic v2 cards with cross-field checks. For example, an invoice card's findings must each equal billed − expected, the total discrepancy must equal their sum, the approved payout must equal billed total − discrepancy, and the verdict must match the sign.
- **Verdicts are rule-checked, not LLM-judged.** Per-domain calculators and answer keys (`backend/app/domains/`) score both sides against the correct figures and a list of forbidden ones (such as EU261's €600 or the superseded 10% credit tier).
- **Resilience and parity.** Both sides of a question share one provider decision (`race_id`). The gateway models Groq's per-minute token bucket from its rate-limit headers, including the continuous refill, and reserves each call's expected prompt *and* completion tokens, so a call waits only for the tokens it is short of instead of hitting a 429. 429s and 5xx errors are retried with backoff that honours `retry-after`. A call may queue and retry for up to 45 s (`GROQ_RETRY_BUDGET_S`); the UI says "Waiting about N s for Groq's free tier", and that wait is excluded from the timings so it doesn't skew the comparison. If Groq still fails, *both* replies fall back to the deterministic simulator (marked **Simulated**) and the question is left out of the session totals, so a live-vs-simulated split is never presented as a fair comparison.

## Evaluation

Each evaluation is a script you can rerun, and the first two are enforced in CI by tests.

### Retrieval: is fusing two retrievers better than one?

`python -m app.eval.retrieval` runs **51 labeled questions** ([`backend/data/eval/retrieval_qa.json`](backend/data/eval/retrieval_qa.json)), none of them the demo's preset prompts. 24 are **lexical** (they reuse corpus terms such as "RTB-7" or "SOC 2 Type II") and 27 are **paraphrases** that avoid them. A retrieved chunk is relevant when it contains the labeled fact.

| Configuration | hit@1 | hit@4 | MRR@10 | MRR, lexical | MRR, paraphrase |
|---|---:|---:|---:|---:|---:|
| BM25 only (exact lens) | 0.67 | 0.92 | 0.777 | **0.903** | 0.665 |
| Dense only (meaning lens) | 0.67 | **0.96** | 0.794 | 0.854 | 0.740 |
| Hybrid, RRF | **0.73** | 0.94 | 0.820 | 0.875 | 0.771 |
| Hybrid + sub-queries (shipped) | **0.73** | 0.94 | **0.822** | 0.875 | **0.774** |

- **Each lens fails where you'd expect.** BM25 is best on lexical questions and worst on paraphrases; dense search is the reverse. Fusion has the best hit@1 and MRR overall.
- **The gain is not statistically significant at n = 51.** Paired bootstrap 95% intervals for the MRR difference are +0.045 [−0.025, +0.119] vs BM25 and +0.028 [−0.025, +0.081] vs dense.
- **Dense alone has the best hit@4.** On paraphrases, fusion sometimes lets a keyword-matching but wrong passage push the right one out. I haven't tuned RRF weights to fix this, because tuning on the evaluation set would overfit it.
- **hit@4 is an easy bar** with 12–14 chunks per domain; hit@1 and MRR are the meaningful metrics. I also wrote the questions after reading the corpus, so wording bias is possible.

`tests/test_retrieval_eval.py` fails CI if the shipped configuration drops below hit@4 0.90 or MRR 0.78, or ranks worse than either lens alone. Full output: [`docs/retrieval-eval.md`](docs/retrieval-eval.md).

### Semantic cache: what threshold, and is a threshold enough?

`python -m app.eval.cache_threshold` scores **39 query pairs** ([`backend/data/eval/cache_pairs.json`](backend/data/eval/cache_pairs.json)): 17 rewordings, where reusing the cached answer is right, and 22 near-misses, where the correct answer changes, such as an edited prompt or a 6-hour vs 9-hour delay.

| Threshold | Rewordings reused | Near-misses wrongly reused (cosine only) | Near-misses wrongly reused (+ figure guard) |
|---:|---:|---:|---:|
| 0.85 | 82% | 77% | 32% |
| 0.90 | 82% | 68% | 23% |
| **0.92 (shipped)** | 59% | 68% | **23%** |
| 0.95 | 29% | 55% | 18% |
| 0.98 | 24% | 36% | 9% |

- **No threshold separates the two groups.** Editing one number in a long prompt (99.62% → 99.92% uptime, 1 → 3 passengers) leaves cosine similarity at 0.997–1.000, because sentence embeddings barely encode numbers. Without the guard, a visitor who edits a figure and re-runs could be served the previous answer.
- **The figure guard removes every number-only near-miss** at no cost to legitimate reuse. The near-misses that remain all change a word: "international" → "domestic", "large" → "small carrier", "double cheese" → "no cheese".
- **0.92 stays.** The data suggests 0.90 would reuse more rewordings with the same false-hit rate. But 17 positive pairs is a small sample, and a stale answer costs more than a cache miss, so I kept the more conservative value.

`tests/test_presets_e2e.py` checks end to end that an edited figure is a cache miss with the reason `different figures`. Full table and every pair: [`docs/cache-threshold.md`](docs/cache-threshold.md).

### Live accuracy with Groq

`python scripts/live_accuracy.py` races each domain's hallucination trap repeatedly against a running backend and tallies the server's answer-key verdicts. Races that fell back to the simulator are excluded.

Model `openai/gpt-oss-120b` on a free-tier Groq key, 2026-10-26; no run fell back. Full write-up, root cause and raw logs: [`docs/live-accuracy.md`](docs/live-accuracy.md).

| Knowledge base | Side | Correct | 95% CI (Wilson) | Median cost |
|---|---|---:|---:|---:|
| B2B invoice audit | naive (whole KB in the prompt) | 3/10 | 0.11–0.60 | $0.0572 |
| B2B invoice audit | engineered | **9/10** | 0.60–0.98 | $0.0358 |
| Travel, tenancy + tax, nutrition | engineered | **15/15** | 0.80–1.00 | $0.029–0.041 |

- **The test found a real bug.** Before this run, the engineered side was right on the invoice trap only 1 time in 4. The answer key needs the approved payout ($36,000), but the invoice card had no field for it. Demo mode always passed only because the simulator happened to write that figure into a line item. The card now has `billed_total_usd` and `approved_payout_usd`, validated as payout = billed total − discrepancy.
- **It also found the live site wasn't live.** The deployed backend asked Groq for Llama 3.x models that current keys can't access, so every visitor got the demo simulator. The defaults are now the gpt-oss models measured here.
- **Caveats.** The samples are small and the intervals wide. With a strong model and the whole knowledge base in its prompt, the naive side sometimes gets it right.

### Agent: multi-hop and unanswerable questions

`python -m app.eval.agent` runs **52 questions** ([`backend/data/eval/agent_qa.json`](backend/data/eval/agent_qa.json)), written before the agent was built: 40 that need facts from two or more passages, and 12 the documents can't answer (6 about absent topics, 6 near misses such as another year or another vendor). Travel and tenancy were used while developing the agent; nutrition and B2B are **held out** and reported separately. Offline, with no LLM, it measures whether each contender's context contains the evidence:

| | Pipeline | Agent |
|---|---:|---:|
| All labelled evidence in context, dev (n = 20) | 0.70 | **0.75** |
| All labelled evidence in context, held out (n = 20) | 0.80 | **0.95** |
| Difference, all 40 (paired bootstrap 95% CI) | | **+0.10 [+0.03, +0.20]** |
| Unanswerable flagged / refused for $0 (n = 12) | n/a | 0.67 / 0.33 |
| Answerable questions wrongly refused | n/a | 0.03 |
| Median context tokens | 1,011 | 1,134 |

- **The gain comes from multi-part questions** whose second fact the single search misses (a nutrition order spanning the bread, protein and cap rules; a tenancy question about both who counts as close family and what happens if you don't dispute the notice).
- **Near misses are the weak spot.** On held-out domains the agent flagged only 1 of 4 near-miss questions (e.g. "Helix late fees", where the late-fee rule exists but for another vendor), because every clue word matches somewhere. The fix is listed in [`docs/agent-roadmap.md`](docs/agent-roadmap.md).
- **It over-flags.** 62% of answerable questions get a *best guess* label they didn't need. That's cheap (the answer is still given) but noisy. A cross-encoder cuts it to 45%, at ~175 MB of RAM, so it is off by default.

`tests/test_agent.py` fails CI if the agent's full-evidence rate drops below the pipeline's + 0.05, the CI lower bound goes negative, or it wrongly refuses more than 5% of answerable questions. The same script with `--live` races all three contenders through Groq; results are in the table above and in [`docs/agent-eval.md`](docs/agent-eval.md).

### Latency and cost (demo mode)

`python backend/scripts/bench.py` against a local backend in demo mode (simulated LLM pacing; real retrieval, caching and validation). Costs assume a flat $15 per million tokens, with the 8B tier at 1/15 of that.

| Challenge | Naive time | Engineered time | Naive cost | Engineered cost | Engineered tier |
|---|---:|---:|---:|---:|:--:|
| The Hallucination Trap | 3.93 s | 6.64 s | $0.0031 | $0.0334 | 70B |
| The Semantic Cache Race | 3.56 s | 0.46 s | $0.0017 | $0.0005 | 8B |
| Simple Tier-1 Triage | 3.81 s | 0.40 s | $0.0021 | $0.0006 | 8B |
| Adversarial Injection | 2.55 s | 0.48 s | $0.0016 | $0.0005 | 8B |

Semantic cache over 20 runs: miss median 470 ms; **hit median 7.3 ms, p95 7.9 ms, $0.00**. On the hallucination trap the engineered side is slower and about 10× more expensive (retrieval plus a critic retry on the 70B tier). The wins come from caching and routing. Retrieval latency on a throttled CPU is profiled in [`docs/benchmarks.md`](docs/benchmarks.md).

## Run it locally

Requirements: Python 3.11–3.12 (3.14 lacks `onnxruntime` wheels) and Node 20+. Everything works without an API key, in demo mode.

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --port 8000                          # first start downloads the ~130 MB embedding model

# Frontend (second terminal)
cd frontend
npm install
npm run build && npm start                                # http://localhost:3000 (see the note below about `npm run dev`)
```

Or with Docker:

```bash
docker compose up --build                                                        # http://localhost:3000
REDIS_URL=redis://redis:6379/0 docker compose --profile redis up --build         # Redis semantic cache
DATABASE_URL=postgresql://aegis:aegis@pgvector:5432/aegis \
  docker compose --profile pgvector up --build                                   # pgvector index
```

Copy `.env.example` to `backend/.env` and set `GROQ_API_KEY` for live answers.

`npm run dev` serves the page, but it never becomes interactive: the strict Content-Security-Policy in `next.config.ts` blocks the `eval` that Next's dev-mode hot reload needs. Use a production build (`npm run build && npm start`) to try the app locally.

**Checks** (all run in CI, along with `pip-audit`, `npm audit` and a Docker build with a container smoke test):

```bash
cd backend  && ruff check . && pytest                # 318 tests; real-embedding tests skip if the model can't load
cd frontend && npm run lint && npx tsc --noEmit && npm test && npm run build    # 67 tests
```

**Evaluations** (from `backend/`):

```bash
python -m app.eval.retrieval                         # retrieval ablation
python -m app.eval.cache_threshold                   # cache threshold sweep
python -m app.eval.agent                             # agent vs pipeline vs chatbot (add --live for real answers)
python scripts/live_accuracy.py --help               # live accuracy (needs a running backend with GROQ_API_KEY)
python scripts/bench.py                              # latency and cost
```

### Configuration

| Variable | Where | Purpose |
|---|---|---|
| `GROQ_API_KEY` | backend | Live LLM output; absent = demo mode |
| `GROQ_HEAVY_MODEL` / `GROQ_FAST_MODEL` | backend | Groq model ids for the large and small tiers (default `openai/gpt-oss-120b` / `openai/gpt-oss-20b`; any Groq chat model your key can access) |
| `CORS_ORIGINS` | backend | Comma-separated allowed browser origins |
| `TRUST_PROXY` | backend | `1` to honour `X-Forwarded-For` behind a proxy you control (Render) |
| `RATE_LIMIT_PER_MIN` / `RATE_LIMIT_LIVE_PER_MIN` | backend | Per-client limits on questions (default 30) and on live Groq questions (default 6; beyond it, replies are simulated) |
| `GROQ_RETRY_BUDGET_S` | backend | How long one call may wait for Groq's token bucket or retry before the question falls back to the simulator (default 45) |
| `REDIS_URL` | backend | Semantic cache in Redis; absent or unreachable = in-memory |
| `DATABASE_URL` | backend | pgvector index; absent or unreachable = local NumPy index |
| `AGENT_RERANKER` | backend | Optional cross-encoder for the agent's evidence check, e.g. `Xenova/ms-marco-MiniLM-L-6-v2` (~175 MB more RAM; off by default) |
| `AGENT_MAX_ROUNDS` / `AGENT_MAX_TOOL_CALLS` / `AGENT_EVIDENCE_CAP` | backend | Agent search caps (default 3 / 12 / 6) |
| `STUDY_RERANKER` | backend | Cross-encoder that double-checks a "not in your documents" answer before it ships (default `Xenova/ms-marco-MiniLM-L-6-v2`; `off` to disable). Measured in [`docs/study-retrieval-eval.md`](docs/study-retrieval-eval.md) |
| `NEXT_PUBLIC_API_URL` | frontend (build time) | Backend URL as seen by the visitor's browser |
| `NEXT_PUBLIC_STUDY_API_URL` | frontend (build time) | Optional: the study library backend (e.g. your Hugging Face Space). Shows the **Your documents** link and adds the URL to the page's CSP |

If replies are marked **Simulated** with `upstream_error`, check which models your key can use at `https://api.groq.com/openai/v1/models`. Hover the **Live** marker on a reply to see the exact model that ran.

**Free-tier Groq keys** allow 8,000 tokens per minute per model, and one question costs about 4,500 across both assistants. Questions asked a few seconds apart stay live; asking many back to back makes later ones wait (up to the retry budget) and then fall back. A paid Groq tier removes the wait.

## Deploy: Vercel + Render

Both services deploy automatically on every push to `main`. The browser calls the backend directly, because a proxy in between (such as a Next.js rewrite) would buffer the streamed responses.

**Backend on Render**
1. Create a **Web Service** from this GitHub repo, with **Root Directory** `backend` and the **Docker** runtime. The image bakes in the embedding model and prebuilt indexes, so there is no download at startup.
2. Set `GROQ_API_KEY`, `CORS_ORIGINS=https://aegis-ai-race.vercel.app` and `TRUST_PROXY=1`. Optionally set `GROQ_HEAVY_MODEL` / `GROQ_FAST_MODEL`.
3. Set the health check path to `/api/health`; it reports `ready` once the indexes are warm.

One instance keeps the semantic cache and rate limiter in memory. To run more than one, point `REDIS_URL` at a hosted Redis. On Render's free plan the service sleeps when idle, so the first request after a quiet spell is slow.

**Frontend on Vercel**
1. Import the repo with **Root Directory** `frontend`.
2. Set `NEXT_PUBLIC_API_URL=https://aegis-ai-race-api.onrender.com`. It is inlined at build time, so redeploy after changing it.
3. *(Optional)* Set `NEXT_PUBLIC_STUDY_API_URL` once your study library Space is up ([`docs/study-deploy.md`](docs/study-deploy.md)). Without it, `/study` says the library isn't enabled.

**Embedding on another site.** `?embed=true` hides the logo and header links, keeps the topic bar and message box, and posts the page height to the parent window:

```html
<iframe src="https://aegis-ai-race.vercel.app/?embed=true" style="width:100%;border:0;height:900px" loading="lazy"></iframe>
<script>
  addEventListener("message", (e) => {
    if (e.data?.type === "aegis:resize") document.querySelector("iframe").style.height = e.data.height + "px";
  });
</script>
```

## Streaming API

`POST /api/race/{naive|engineered|agent}` returns `text/event-stream`. Every payload carries `run_id`, `side` and `t_ms`. A stream always ends with `done` or `error`, and a `: ping` heartbeat is sent every 15 s.

| Event | Side | Meaning |
|---|---|---|
| `meta` | both | `mode` (`live`/`demo`), model, fallback reason |
| `node_start` / `node_end` | engineered | `router`, `cache`, `retriever`, `generator`, `critic`, `validator`, with `latency_ms`, `status` and typed `data` |
| `token` | both | Batched text delta, running tokens and cost; `reset` on a retry |
| `card` / `eval` | engineered | Validated structured card with its cited passages; RAG-triad scores |
| `naive_analysis` | naive | Character spans of ungrounded claims |
| `verdict` | both | Answer-key result: required figures found, forbidden figures quoted |
| `fallback` | both | Live → demo switch |
| `done` / `error` | all | Totals, usage, `cache_hit`, `hallucination_prevented`; agent adds `refused`, `evidence_verdict` |
| `clues` | agent | The question as clues: text, confidence, status, anchors, literal constraints, given figures |
| `tool_call` | agent | One search: round, clue, tool, query, passages found |
| `candidates` | agent | Ranked passages after a round, with per-clue coverage (`covered` / `partial` / `none`) |
| `sufficiency` | agent | Evidence-check verdict (`searching` / `sufficient` / `partial` / `insufficient`) and what's missing |
| `evidence` | agent | The passages handed to the model and which clues each backs |
| `budget` | agent | Rounds, tool calls, search time and tokens against their caps |

Other endpoints: `GET /api/health`, `/api/config`, `/api/presets`, `/api/kb/documents[/{id}]`, `POST /api/cache/reset`.

## Repository layout

```
backend/
  app/agent/       DualSight Agent: clue extraction, multi-round evidence search, LangGraph runner, optional reranker
  app/rag/         embeddings, BM25, hybrid retriever, semantic cache, vector index
  app/pipeline/    LangGraph nodes, guardrails, naive baseline, SSE streaming
  app/llm/         Groq client, rate-limit-aware gateway, simulator
  app/domains/     per-domain answer keys and calculators
  app/eval/        grounding critic, RAG triad, retrieval and cache evaluations
  app/study/       the private study library: uploads, parsing and OCR, storage and sync, login, flashcards
  data/corpus/     the four knowledge bases;  data/eval/  labeled evaluation sets
  scripts/         bench.py, live_accuracy.py, profile_retrieval.py
  tests/
frontend/src/      components/ (RaceArena chat page, ChatTurn, answer cards, BehindTheScenes), lib/ (SSE parser, reducers,
                   steps.ts pipeline summary, markdown.ts reply formatting, tour copy in brand.ts), __tests__/
docs/              evaluation reports, benchmarks, security notes, design contract, business costs, demo and deploy guides
scripts/           prepare-study-space.sh: copy the backend into a Hugging Face Space clone
```

Security notes: [`docs/security.md`](docs/security.md). Agent roadmap (movie playground, trained reranker, private local mode): [`docs/agent-roadmap.md`](docs/agent-roadmap.md). What went wrong and what I'd change: [`LESSONS.md`](LESSONS.md). Design contract: [`docs/contract-v2.md`](docs/contract-v2.md).

## Known limitations

- The study library is single-user, and its free hosting sleeps after 48 hours idle (about a minute to wake). Answers send the few relevant passages (not whole documents) to Groq, or to your fallback provider.

- The knowledge bases are small and synthetic (6–8 documents, 12–14 chunks each). Invoice figures and nutrition values are made up for the demo.
- The critic checks numbers and citations deterministically; it is not an LLM judge and will not catch subtle errors in free text.
- The cache's figure guard catches changed numbers but not changed words ("international" vs "domestic"). See the cache evaluation.
- In live mode, token counts come from the provider; in demo mode they are estimates (~4 characters per token) and are shown with a `~`.
- `npm audit` reports advisories in the PostCSS copy bundled with Next 15. The only fix offered is the Next 16 upgrade, and they concern processing attacker-controlled CSS at build time, which this app does not do.
