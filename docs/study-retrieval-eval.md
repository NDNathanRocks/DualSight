# Study library: how accurate is it, and can we do better?

Measured December 2026. Reproduce with `cd backend && python -m app.eval.study_retrieval` (search, offline) and `python -m
app.eval.study_live` (live answers; needs a Groq key). Datasets download into `backend/.cache/eval`, never committed.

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

## Decisions from the retrieval benchmark

- **No reranker on every search.** It ranks the best passage higher (SQuAD: first result right 79% → 92% of the
  time), but the agent already sends up to six passages, so the right one was there anyway: end-to-end recall moved by
  one or two questions in 300, within noise, at 3–5x the search time. (`AGENT_RERANKER` still turns it on.)
- **Keep `bge-small`.** `bge-base` helps on scientific claims (+3 points R@5) and is slightly worse on Wikipedia, at 3x
  the memory and far slower indexing on a 2-vCPU host. Switching would also mean re-indexing every saved library.
- **Sending more passages doesn't help.** Evidence recall is the same with 6, 8 or 10 passages (SQuAD 0.967, SciFact
  0.780): the misses are passages the search never surfaces, not ones cut off by the limit.

## Round two: where answers actually went wrong, and the fixes

Searching well isn't the same as answering well, so this round looked at verdicts and live answers.

### 1. Wrong refusals: a second opinion before "not in your documents"

The agent refuses for free (no model call) when no part of the question is covered. On answerable questions that
happened 9 times in 300 on SQuAD and 24 on SciFact, and in 7 and 14 of those the right passage was already in hand.
Plain similarity can't tell those apart from truly off-topic questions (the score ranges overlap), but a cross-encoder
can:

| Questions about to be refused | Cross-encoder relevance, median |
|---|---:|
| Right passage present (SQuAD / SciFact) | 0.93 / 0.77 |
| Topic absent: the other dataset's questions | 0.000 / 0.000 (90% below 0.01) |

So a refusal now gets a second opinion from `Xenova/ms-marco-MiniLM-L-6-v2` (`STUDY_RERANKER`, ~80 MB, baked into the
image), and the passages go to the answer model when it scores 0.3 or more. It only runs on questions about to be
refused, so normal questions cost nothing extra. At 0.3: SQuAD 6 of 7 wrong refusals fixed, SciFact 10 of 14, while
only 2 of 228 off-topic questions are let through (and the answer model still checks those).

### 2. Typos: corrected against your own notes

One misspelled word used to sink a question: the keyword search misses it and the coverage check reads an unknown
word as "the notes don't cover this". Questions are now corrected against the library's own vocabulary
(`app/study/spell.py`: Damerau-Levenshtein, one edit in 5–7 letter words, two in longer ones, 6–18 ms per question).
It can only correct *to* a word in your documents, so genuinely off-topic words are left alone. The app shows what it
did ("Read 'pleuobrachia' as 'pleurobrachia'").

| One typo per question (300 each) | Right passage reaches the model | Wrongly refused |
|---|---:|---:|
| SQuAD, before | 0.913 | 50 |
| SQuAD, with correction | **0.970** (clean: 0.967) | **6** |
| SciFact, before | 0.733 | 38 |
| SciFact, with correction | **0.780** (clean: 0.780) | **20** |

Clean questions are unaffected (0.967 → 0.970, 0.780 → 0.780) and off-topic questions are still refused
(127 → 127 and 101 → 98 of 150).

### 3. The answer model: synonyms match, changed premises don't

Live answers (`python -m app.eval.study_live`, 35 Wikipedia articles uploaded through the API, `gpt-oss-120b`) showed
two opposite errors: refusing because the passage said "British" where the question said "English", and answering a
trick question about a move "to Wola" with the passage's fact about a move "to Warsaw". The answer instructions now
say both: synonyms, paraphrases and misspellings match; a different person, place, date or number, or an inverted
premise, does not carry over.

| Live, same questions, same grader | Before round two | After |
|---|---:|---:|
| Answerable (SQuAD) | 18/25 | 18/25 |
| Answerable, but the search alone refuses | 5/9 | **7/9** |
| Trick questions (SQuAD v2 unanswerable): refused or gap named | 4/8 (50%) | **9/15 (60%)** |
| Off-topic questions refused | 10/10 | 10/10 (9 at no cost) |

(The "before" trick figure counts only the 8 answers the model produced; 7 more hit Groq's per-minute limit, so the
eval now paces itself.) The grader is SQuAD-style word overlap, no LLM judge.

### What's left, honestly

- **2 of 25 answerable misses are search misses** (the passage ranks 7th or lower). Four more are defensible readings
  of ambiguous questions: the model named a different true action for "what did the English do", or read "Columbia
  President" as Columbia University rather than Colombia.
- **Trick questions are the hardest case.** About 4 in 10 still get answered when the question swaps one detail
  ("forced from Parliament" vs "resigns"). These are written to fool readers; the "Partly covered" label and the
  numbered sources are the defence, so check the passage when it matters.
- **Free-tier limits.** Groq allows about 8,000 tokens a minute; an answer uses about 2,000. Asking faster than one
  question every ~15 seconds falls back to showing passages (clearly labelled) instead of failing.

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
as planned in [agent-roadmap.md](agent-roadmap.md). With the right passage already reaching the model for 97% of
note-like questions, typos included, that's worth doing only if a specific course shows misses. The benchmark above is the yardstick to prove a gain before shipping.
