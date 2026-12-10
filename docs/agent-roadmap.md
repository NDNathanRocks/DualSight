# DualSight Agent: roadmap

This is the plan for the agent and its pages: what has shipped, what's next, and the decisions each later phase needs. It replaces the original build brief. Where newer research or the code disagreed with that brief, it says so, with a source.

## Status

| Phase | Ships | Gate | Status |
|---|---|---|---|
| 0 | Eval sets + baseline numbers | Baseline report committed | **Done.** 40 multi-hop + 12 unanswerable questions (`backend/data/eval/agent_qa.json`); report in [agent-eval.md](agent-eval.md) |
| 1 | Agent loop + third race column + clue grid | Beats the pipeline on multi-hop; no regression | **Done.** Full-evidence rate 0.85 vs 0.75, 95% CI of the difference [+0.03, +0.20], enforced in CI (`tests/test_agent.py`); all 300 earlier tests still pass |
| 2 | "Find that movie" playground | Beats single-shot search on top-1; works at 390 px | Not started: **needs a data-source decision** (below) |
| 3 | "Try it yourself" uploads | Every fixture passes; security tests pass | **Done, as the study library** (`/study`, `app/study`): PDF, Office, links and photos with RapidOCR, every security item below with a test (`tests/test_study.py`), on a free Hugging Face Space. See [study-deploy.md](study-deploy.md) and [demo-guide.md](demo-guide.md) |
| 4 | Trained reranker | Held-out MRR gain with a CI, or documented as not worth it | Not started; the off-the-shelf baseline is measured already |
| 5 | Core package, CLI, offline mode | Offline socket test passes; guides updated | Not started: **needs a local-model decision** (below) |

## What phase 1 built, and how it differs from the brief

- **Clue extraction is rule-based, not an LLM call.** The brief asked for structured LLM output. A deterministic extractor (`app/agent/clues.py`) costs no tokens, which matters on Groq's free tier where a race already spends about 4,500 of the 8,000 tokens per minute. It also runs in CI and demo mode, and it can be tested. Its weak spots are coreference ("that sauce") and very long single sentences. The SSE `clues` event carries `source: "rules" | "llm"`, so an LLM extractor can be added behind a flag and A/B tested with the existing eval.
- **The sufficiency judge is deterministic, and no LLM judge was needed.** Coverage is IDF-weighted lexical overlap with hard literal constraints (years and codes) and an entity check, plus a small dense or cross-encoder term. This follows the 2026 line of work separating *relevant* from *sufficient* evidence ([Relevance Is Not Sufficient Evidence, arXiv 2609.37469](https://arxiv.org/html/2609.37469v1); [Sufficient Context, Joren et al. 2025](https://arxiv.org/abs/2411.06037)). A small frozen model abstains when context is missing but not when it is misleading ([AACL 2026](https://aclanthology.org/2026.aacl-long.153/)), so the gap check runs *before* generation rather than relying on the prompt.
- **Exact search is a first-class tool.** "Is Grep All You Need?" ([arXiv 2605.15184](https://arxiv.org/abs/2605.15184)) found lexical search won all ten harness and model pairs with inline results, but also that the harness mattered as much as the retriever. So the agent gets both lenses and picks per clue, and the eval reports both.
- **`structured_query` is a table-row lookup**, not SQL. The corpora's only structured data are Markdown tables, so the "semantic layer" is the declared table headers and row names. A real metric layer belongs with phase 2's movie metadata (year, runtime, genre), where filters actually help.
- **Cross-encoder reranking is built but off by default.** `Xenova/ms-marco-MiniLM-L-6-v2` via fastembed adds no new dependency. On this eval it raised gap detection from 0.67 to 0.75 and cut false "incomplete" flags from 0.62 to 0.45. But it adds about 175 MB of RAM, which doesn't fit Render's 512 MB free instance next to the embedding model. Turn it on with `AGENT_RERANKER=Xenova/ms-marco-MiniLM-L-6-v2` on a larger host.
- **The agent never uses the semantic cache.** Every answer is re-derived from evidence. That is the point of the third column, and it keeps cache-hit numbers from flattering it.

Known gaps, to fix with evidence from the eval:
1. **Near-miss gaps on held-out domains.** Questions like "Helix late fees" (the late-fee rule exists, but for Northwind) or "Northwind Managed Database fee" (the service exists; the fee doesn't) score as covered, because every clue word matches. Fix: an entity-binding check (the anchor and the asked-for attribute must co-occur in one sentence), or an LLM judge only for clues scoring 0.6–0.8.
2. **False "incomplete" flags** on answerable questions (0.45–0.62) make "best guess" labels too common. The answer is usually still right; the label is just over-cautious. Same fix as above, plus learned coverage (phase 4 stretch: distil the judge into a classifier).
3. **The verdict bar still compares two contenders.** It should name the agent, and the session scoreboard should rank all three by cost per correct answer.

## Phase 2: "Find that movie" (decisions needed)

**Data source: pick one before building.**

| Option | Licence | Fit |
|---|---|---|
| **Wikipedia plot summaries + Wikidata metadata** (recommended) | Text CC BY-SA 4.0 (attribution and share-alike apply to the *corpus*, not our code); Wikidata CC0 | Free, reproducible from a dump or the API, structured year/genre/cast/runtime/country. Show attribution per film in the UI. |
| CMU Movie Summary Corpus | Derived from Wikipedia (CC BY-SA) | 42k plots, but frozen in 2012 and the metadata is patchy |
| TMDB API | TMDB terms: attribution, no caching beyond their limits, commercial use needs approval | Best metadata, but the terms fit a hosted demo poorly |

**Eval data:** the TREC 2025 Tip-of-the-Tongue track ([trec-tot.github.io](https://trec-tot.github.io/)) publishes movie queries. Check the query licence (Reddit-sourced queries have their own terms) before using them. Otherwise, hand-write at least 50, with about 10 that deliberately misremember a detail.

**Design notes:** the clue chips, candidate list and grid from phase 1 carry over directly. Add `structured_query` over a small metric layer (year range, runtime band, genre, country) for clues like "90s" or "French". Follow-ups ("no, it's older than that") edit the clue list and re-run from the current candidates. Hedged clues already exist (dashed chips, dropped when nothing matches).

## Phase 3: "Try it yourself" (done: the study library)

Decided: option (b), lightweight parsers (pypdfium2, python-docx, python-pptx, openpyxl) plus RapidOCR (ONNX) in a separate process with a timeout. It fits a free 16 GB Hugging Face Space without Docling's layout models. Instead of a per-session index with a TTL, uploads go to a password-protected personal library synced to a private dataset, because that is what daily study needs. The notes below were the plan.

- **Parser:** [Docling](https://github.com/docling-project/docling) (MIT) handles PDF, DOCX, PPTX, XLSX, HTML and images with layout and OCR, but needs about 1–2 GB of RAM with its layout models. Options: (a) a separate parse worker on a bigger instance, (b) Docling with OCR off on the main host and a lighter OCR (RapidOCR/ONNX) behind a flag, or (c) parse in the browser for text formats only. **This changes the deploy target, so it's your call.**
- **Contextual chunks:** prepend a one-line document and section summary to each chunk before embedding (Anthropic's contextual retrieval). Generate the summary with the fast model at ingest; with no key, use the title + heading path.
- **Security checklist** (from the brief; each needs a test): type allowlist by magic bytes, not extension; size and page caps; parsing in a subprocess with a timeout and memory limit; per-session ephemeral index with a TTL; no document content in logs; SSRF guard for URLs (resolve, block private, loopback and link-local addresses, re-check after every redirect, cap bytes); prompt-injection stripping applied to document text through the existing guardrail; a visible "don't upload confidential information" notice.

## Phase 4: training a reranker

Plan as in the brief: synthetic queries from the corpus with the fast model; hard negatives from BM25 and dense search; LLM-judge noise filter; fine-tune `cross-encoder/ms-marco-MiniLM-L6-v2` with Sentence Transformers v4's `CrossEncoderTrainer`; export to ONNX so it drops into `AGENT_RERANKER`. Evaluate on **held-out domains only**, with the same paired bootstrap as `docs/retrieval-eval.md`. The baseline to beat is already in agent-eval.md (off-the-shelf MiniLM). Stretch goal: distil the sufficiency check into a logistic or MiniLM classifier, using the agent's own coverage features as inputs and the eval labels as targets.

## Phase 5: private local mode (decisions needed)

- **Package:** move `app/agent`, `app/rag`, `app/eval` and the LLM gateway into `dualsight_core` with a `dualsight ingest|ask` CLI. The FastAPI app becomes one client.
- **Providers:** the gateway already speaks the OpenAI-compatible chat API, so a local server (llama.cpp `llama-server`, Ollama or vLLM) is a base-URL change. **Pick the local model with its licence in mind:** gpt-oss-20b (Apache 2.0, the model the fast tier already uses) is the natural choice; Qwen3 and Mistral Small variants are also Apache 2.0; Llama-family licences carry use restrictions.
- **`DUALSIGHT_OFFLINE=1`:** fastembed models must be pre-cached (`FASTEMBED_CACHE_PATH`), HF Hub telemetry off (`HF_HUB_OFFLINE=1`), and a pytest fixture that monkeypatches `socket.connect` to fail on any non-loopback address. The privacy guarantee then covers exactly what that test proves, and `docs/run-privately.md` should say that and nothing broader.
