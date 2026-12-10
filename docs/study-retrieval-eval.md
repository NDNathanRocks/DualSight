# Study library: how accurate is it, and can we do better?

Measured December 2026. Reproduce with `cd backend && python -m app.eval.study_retrieval` (downloads the two public
datasets into `backend/.cache/eval` on first run; nothing is committed).

## What the study library is

It is **hybrid RAG with an agent on top**, not a plain chatbot and not a trained model:

1. **Hybrid retrieval.** Every passage is indexed two ways: BM25 keyword search (exact terms, codes, names) and dense
   embeddings (`bge-small-en-v1.5`, meaning and paraphrase). The two rankings are fused with Reciprocal Rank Fusion.
   Passages carry their document title and section (contextual chunking), so a bare paragraph still says what it is
   about.
2. **Agentic search.** The question is split into clues. For each clue the agent chooses exact, meaning or hybrid
   search, scores every passage against every clue, and searches again with rewritten queries for clues nothing
   covers yet (up to 3 rounds). If the evidence isn't there, it says so and spends no LLM tokens.
3. **Grounded answering.** Only the selected passages go to the answer model (`gpt-oss-120b` on Groq), which must
   cite them. A fact-checker sends back any figure that isn't in the passages; the model also reports what the
   passages don't cover, which the app shows as "Partly covered" with the gap named.

Compared with a plain chatbot that reads everything: on the race's own evaluation ([agent-eval.md](agent-eval.md)) a
plain chatbot got 26/30 multi-hop questions right but shipped 13 claims the documents don't support; the agent got
27/30 and shipped none, at about half the cost per correct answer. The gap grows with library size: a chatbot can't
read a semester of notes on every question; retrieval can.

## Benchmark: does the right passage reach the answer model?

Two public datasets with human relevance labels, run through the study app's own chunker:

- **SciFact** (BEIR): 5,183 scientific abstracts (9,147 passages), 300 test claims. Hard: claims paraphrase papers.
- **SQuAD v2 dev**: all 1,204 paragraphs of 35 Wikipedia articles (1,413 passages), 300 sampled answerable questions.
  The closer match to course notes.

### Retrieval quality (hybrid search alone)

| Configuration | SciFact R@1 | SciFact R@5 | SciFact nDCG@10 | SQuAD R@1 | SQuAD R@5 | SQuAD nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| `bge-small-en-v1.5` (shipped) | 0.597 | 0.797 | 0.719 | 0.787 | 0.963 | 0.892 |
| `bge-small` + query instruction | — | 0.797 | 0.711 | — | 0.963 | 0.901 |
| `bge-base-en-v1.5` + instruction (3x larger) | — | 0.827 | 0.726 | — | 0.957 | 0.899 |
| shipped + MiniLM-L-6 reranker (top 30) | 0.593 | — | 0.714 | 0.907 | — | 0.949 |
| shipped + MiniLM-L-12 reranker (top 30) | 0.613 | — | 0.730 | 0.917 | — | 0.955 |

(— = not reported by that run.) SciFact's published BM25 baseline is nDCG@10 0.665, so hybrid search is well above it.

### End to end: evidence the study agent actually hands to the answer model

| Configuration | SciFact | SQuAD v2 dev | Search time / question |
|---|---:|---:|---:|
| Shipped (no reranker) | **0.780** | **0.967** | 14–64 ms |
| + MiniLM-L-6 reranker | 0.773 | 0.967 | 46–133 ms |
| + MiniLM-L-12 reranker | 0.773 | 0.970 | 68–182 ms |

## Decisions

- **No reranker by default.** It ranks the best passage higher (SQuAD: first result right 79% → 92% of the time), but the agent already
  sends up to six passages, so the right one was there anyway: end-to-end recall moved by one or two questions in 300,
  within noise, for 130 MB of RAM and 3–5x the search time. It stays available as `STUDY_RERANKER`.
- **Keep `bge-small`.** `bge-base` helps on scientific claims (+3 points R@5) and is slightly worse on Wikipedia, at 3x
  the memory and far slower indexing on a 2-vCPU host. Switching would also mean re-indexing every saved library.
- **Where the remaining misses are.** On note-like material, 97% of questions get the right passage. The other 3%,
  and most SciFact misses, are questions worded very differently from the source. The agent's honest "not in your
  documents" / "Partly covered" labels are the safeguard there.

## Should we train a model? (RTX 5080, 16 GB)

**Not to hold your notes.** Training facts into a model is the weaker approach for this job:

- Retrieval beats fine-tuning at adding knowledge, both for facts a model has seen and for new ones
  ([Ovadia et al., EMNLP 2024](https://arxiv.org/abs/2312.05934)), and fine-tuning on facts a model didn't know makes
  it *more* likely to hallucinate ([Gekhman et al., EMNLP 2024](https://arxiv.org/abs/2405.05904)).
- A trained model can't cite the passage it used or say "that isn't in your notes", and every new upload would need
  retraining. With RAG a new file is searchable seconds after upload.
- A 16 GB card can fine-tune a 7–8B model with QLoRA, but that model writes worse answers than `gpt-oss-120b`, and
  hosting it at home means your PC must be on for "access from anywhere".

**Where the GPU could help later:** fine-tuning the *search* models (the reranker or embedder) on your own subject,
as planned in [agent-roadmap.md](agent-roadmap.md). With retrieval already at 97% on note-like text, that's worth
doing only if a specific course shows misses. The benchmark above is the yardstick to prove a gain before shipping.
