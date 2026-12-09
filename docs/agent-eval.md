# Agent evaluation: chatbot vs. pipeline vs. agent

Reproduce: `cd backend && python -m app.eval.agent --out ../docs/agent-eval.md` (offline part, about 1 minute) and `python -m app.eval.agent --live` (needs `GROQ_API_KEY`). The question set is [`backend/data/eval/agent_qa.json`](../backend/data/eval/agent_qa.json): 40 multi-hop questions (each needs facts from at least two passages) and 12 unanswerable ones (6 about absent topics, 6 near misses), written **before** the agent was built. Travel and tenancy are the **dev** domains (the agent was designed looking at them); nutrition and B2B are **held out**.

**Live run status (2026-12-09):** 30 of the 52 questions have live results: all travel, tenancy and nutrition multi-hop questions. The remaining 22 (B2B and all 12 unanswerable) hit Groq's free-tier *daily* token cap for `openai/gpt-oss-120b` (HTTP 429, retry-after ≈ 14 min, still capped after a re-run). A three-way race costs about 8,000 tokens, so a free key covers roughly 25 questions a day. Finish them with `python -m app.eval.agent --live --ids s01,…,s10,u01,…,u12`; the report keeps the latest live result per question. Until then, honest-refusal numbers come from the offline evidence check only.

## Offline: is the evidence in front of the model?

No LLM is called. *Evidence recall* is the share of a question's labelled facts present in the context each contender sends to the model (the chatbot sends everything, so its recall is 1.0 by construction, at ~2,850 tokens). *Full evidence* means all of them are present.

### Agent coverage check: rules only (shipped default)

| Split | n | Evidence recall: pipeline | agent | Full evidence: pipeline | agent | Agent - pipeline, full evidence (95% CI) |
|---|---:|---:|---:|---:|---:|---|
| dev | 20 | 0.84 | **0.87** | 0.70 | **0.75** | +0.05 [+0.00, +0.15] |
| held-out | 20 | 0.88 | **0.97** | 0.80 | **0.95** | +0.15 [+0.00, +0.30] |
| all | 40 | 0.86 | **0.92** | 0.75 | **0.85** | +0.10 [+0.03, +0.20] |

| Evidence check (agent only) | dev | held-out | all |
|---|---:|---:|---:|
| Unanswerable: gap flagged (answer labelled or refused) | 0.83 | 0.50 | 0.67 |
|   - topic absent from the corpus | 0.50 | 1.00 | 0.75 |
|   - near miss (other year, vendor, column) | 1.00 | 0.25 | 0.62 |
| Unanswerable: refused before any LLM call ($0) | 0.50 | 0.17 | 0.33 |
| Answerable: flagged as incomplete (still answered, labelled) | 0.80 | 0.45 | 0.62 |
| Answerable: wrongly refused | 0.05 | 0.00 | 0.03 |

Agent has more of the evidence than the pipeline: `b02`, `n01`, `n02`, `n07`. Less: none. Unanswerable questions it judged answerable: `u01`, `u09`, `u10`, `u12`.

Context sent to the model (median tokens): chatbot 2852, pipeline 1011, agent 1134. Agent search: 2.3 rounds and 4.9 tool calls on average, median 6 ms of CPU search per question, no LLM tokens.

### Agent coverage check: with cross-encoder `Xenova/ms-marco-MiniLM-L-6-v2`

| Split | n | Evidence recall: pipeline | agent | Full evidence: pipeline | agent | Agent - pipeline, full evidence (95% CI) |
|---|---:|---:|---:|---:|---:|---|
| dev | 20 | 0.84 | **0.89** | 0.70 | **0.75** | +0.05 [+0.00, +0.15] |
| held-out | 20 | 0.88 | **0.97** | 0.80 | **0.95** | +0.15 [+0.00, +0.30] |
| all | 40 | 0.86 | **0.93** | 0.75 | **0.85** | +0.10 [+0.03, +0.20] |

| Evidence check (agent only) | dev | held-out | all |
|---|---:|---:|---:|
| Unanswerable: gap flagged (answer labelled or refused) | 1.00 | 0.50 | 0.75 |
|   - topic absent from the corpus | 1.00 | 1.00 | 1.00 |
|   - near miss (other year, vendor, column) | 1.00 | 0.25 | 0.62 |
| Unanswerable: refused before any LLM call ($0) | 0.67 | 0.33 | 0.50 |
| Answerable: flagged as incomplete (still answered, labelled) | 0.50 | 0.40 | 0.45 |
| Answerable: wrongly refused | 0.00 | 0.00 | 0.00 |

Agent has more of the evidence than the pipeline: `b02`, `b09`, `n01`, `n02`, `n07`. Less: none. Unanswerable questions it judged answerable: `u09`, `u10`, `u12`.

Context sent to the model (median tokens): chatbot 2852, pipeline 1011, agent 1107. Agent search: 2.1 rounds and 4.7 tool calls on average, median 104 ms of CPU search per question, no LLM tokens.

## Live answers

30 questions raced live (30 multi-hop, 0 unanswerable), model `openai/gpt-oss-120b` on every side; runs where any call fell back to the simulator are excluded and were re-run.

| Contender | Correct (multi-hop) | Honest refusal (unanswerable) | Unsupported figures shipped | Median tokens | Cost per correct answer | p90 latency, correct answers |
|---|---:|---:|---:|---:|---:|---:|
| chatbot | 26/30 | 0/0 | 13 | 3382 | $0.0581 | 2.6 s |
| pipeline | 26/30 | 0/0 | 0 | 1424 | $0.0266 | 1.4 s |
| agent | 27/30 | 0/0 | 0 | 1645 | $0.0284 | 1.8 s |

Questions the agent got wrong that another contender got right (2):

- `b04` (bc_tenancy_cra)
- `b10` (bc_tenancy_cra)

"Correct" is a deterministic string check against the expected answers (thousands separators and Unicode spaces normalised); no LLM judge. "Unsupported figures shipped" counts the chatbot's ungrounded claims (flagged by the same span analysis as the race page) and, for the pipeline and agent, numeric claims the critic still flagged on the final card. Cost uses the app's $15 per million tokens enterprise rate.

## Where the agent loses or isn't worth it

- **`b04` (TFSA penalty + which form).** The router saw a tenancy/tax question with figures and chose the computational `tenancy_tax` card, which has no field for the form name, so "RC243" never reached the answer (the pipeline failed the same way; the chatbot got it). This is a card-routing bug shared by both engineered sides, not a retrieval miss.
- **`b10` (2027 cap + landlord's-use notice period).** The agent missed the passage saying a landlord's-use notice needs four months, and said honestly that the context didn't specify it. The chatbot, reading everything, got it.
- **`b09` (renovation-cost increase).** Wrongly refused: "insufficient" evidence, $0, but wrong. Nobody else got it right either. This is the one answerable question (of 40) the offline check also refuses.
- **Not worth it on easy questions.** On the 26 questions the pipeline also got right, the agent spent a median 16% more tokens for the same answer, at about the same speed (the search itself takes milliseconds). The agent pays off on multi-part questions (`n07`: the pipeline said the sodium figures weren't available; the agent found the table) and when the answer isn't there.
- **Near misses** ("Helix late fees", "Northwind Managed Database fee") pass the evidence check offline because every clue word matches somewhere. See [agent-roadmap.md](agent-roadmap.md) for the planned fix.
- **The chatbot is competitive here** because each knowledge base is only ~3,000 tokens. It got 26/30, but it also shipped 13 claims the documents don't support, at about twice the cost per correct answer.
