# DualSight for businesses: what it does, what it costs, what it takes

This page is for anyone deciding whether DualSight is worth running for a team: a small business, a mid-sized company or an enterprise. It covers what the product is, what each size of deployment costs per month, and what would still need building.

**All prices were checked on 9 December 2026** from the providers' own pricing pages (links at the end). Prices change; re-check before quoting them to a customer. Figures marked *estimate* are my assumptions, and each one says what it rests on.

## What a business gets

DualSight answers staff questions from the company's own documents (contracts, policies, price lists, SLAs, manuals) in a way that can be checked:

| What it does | Why a business cares |
|---|---|
| **Every claim cites the passage it came from**, one tap to read it | Finance, compliance and support staff can verify an answer in seconds instead of trusting it |
| **Checks every figure against the documents before answering**, and rewrites a draft once if a number isn't backed | Wrong amounts are the expensive mistakes: overpaid invoices, wrong refunds, wrong SLA credits |
| **Says "not enough evidence" instead of guessing**, at $0, when the documents don't cover the question | No confident made-up policy; the gap is visible, so someone can fill it |
| **Strips instructions hidden in questions or documents** ("ignore your rules…") | A shared document or a customer email can't take over the assistant |
| **Remembers checked answers** and answers repeats instantly for $0, unless a number in the question changed | Common questions cost nothing after the first time |
| **No model training.** Update a document and the next answer uses it | No ML team, no retraining cycle, no stale model |

The evidence is in this repo, reproducible with one command each: on the invoice-audit trap a plain chatbot got the money right 3 times in 10 and DualSight 9 in 10, at a 37% lower median cost per question. On 30 live multi-hop questions, the plain chatbot made 13 claims its documents didn't support; DualSight and the agent made none ([README → What I measured](../README.md#what-i-measured), [agent-eval.md](agent-eval.md)).

### The three contenders, and which one a business would run

- **The plain chatbot** exists only to show the problem. It pastes every document into the prompt. That works for a 3,000-token demo library. It stops working on a real company library, which doesn't fit in the model's context window (131,000 tokens for gpt-oss-120b, about 250 pages). Before that point, every question pays to re-read everything.
- **DualSight (the pipeline)** is the fast default: one search, a fixed answer format, and the fact-check. It suits FAQ-style questions with one answer in one place.
- **The DualSight Agent** breaks a question into clues and searches until each is backed by a passage. It suits multi-part questions ("which rules does this order break?", "what's the credit and the deadline to claim it?") and questions the documents might not answer. It costs about 15% more tokens than the pipeline and gets more right on multi-part questions.

A production deployment runs the agent behind the scenes for hard questions and the pipeline for easy ones. The race view, with all three side by side, is the sales demo.

## What one question costs

The token counts come from the live evaluation: a median of 1,645 tokens for the agent and 1,424 for the pipeline, about 1,350 of them prompt and 300 answer. I round up to $0.001 per question on Groq to cover the occasional fact-check retry.

| Model and provider | Price per 1M tokens (input / output) | Cost per question (agent) |
|---|---|---:|
| **gpt-oss-120b on Groq** (what the demo uses) | $0.33 / $0.71 | **≈ $0.0007** (budget $0.001) |
| gpt-oss-20b on Groq (the "easy question" tier) | $0.17 / $0.36 | ≈ $0.0003 |
| Gemini 3.8 Flash, paid tier, from 1 Jan 2027 | $1.50 / $7.50 (half that until 31 Dec 2026) | ≈ $0.0043 |
| A frontier-priced model, at the app's built-in $15 per 1M blended | $15 blended | ≈ $0.025 |
| *The plain chatbot on a 200-page library* (≈100,000 prompt tokens) on Groq 120b | $0.33 / $0.71 | ≈ $0.034, **about 50 times the agent** |

The last row is the main business argument. Retrieval keeps the prompt at about 1,350 tokens however large the library grows; pasting everything in grows the cost with every page, then stops fitting at all.

## Monthly cost by company size

The volume assumptions are *estimates*: about 100 questions per working day for a small team, 1,000 for a mid-sized company and 25,000 for an enterprise.

### Model spend per month

| | **Small business**: 2,000 questions | **Mid-sized**: 20,000 questions | **Enterprise**: 500,000 questions |
|---|---:|---:|---:|
| gpt-oss-120b on Groq | $2 | $20 | $500 |
| Gemini 3.8 Flash (2027 price) | $9 | $86 | $2,150 |
| Frontier-priced model ($15 per 1M) | $50 | $500 | $12,500 |
| *Plain chatbot, 200-page library, Groq 120b* | *$68* | *$680* | *$17,000*, and most enterprise libraries don't fit at all |

The semantic cache answers exact repeats for $0. Support desks often see many repeats, but I don't count on the cache in these totals.

### Total running cost per month (hosting plus model)

| | **Small business** (5–50 staff, one team, up to ~5,000 pages) | **Mid-sized** (50–500 staff, several teams, ~50,000 pages) | **Enterprise** (thousands of staff, millions of pages, regulated data) |
|---|---|---|---|
| App server | Render 1 CPU / 2 GB, **$25**, or a Hugging Face Space "CPU upgrade" (8 vCPU / 32 GB), **$22** | 2 × Render 4 CPU / 8 GB for redundancy, **$350**, plus Render Pro workspace **$25** | In the customer's own cloud account (AWS, Azure or GCP), autoscaled: *estimate* **$1,000–3,000** |
| Database and search | SQLite on disk plus a private HF dataset backup (as the study app does today), **$0–9** | Managed Postgres with pgvector (already an optional dependency), **$55–100**; Redis for the shared cache and rate limits (already supported via `REDIS_URL`), **$10–30** | Postgres/pgvector or OpenSearch at scale, with replicas: *estimate* **$500–2,000** |
| Frontend | Vercel Pro, **$20** (the free Hobby plan is for non-commercial use only) | Vercel Pro, 3 developer seats, **$60** | Vercel Enterprise, or self-hosted Next.js: *quote* |
| Model | Groq, **$2–10** | Groq, **$20–100** | Self-hosted gpt-oss-120b on 2 × A100 80 GB for redundancy, **$3,600** (Hugging Face Inference Endpoints, $2.50 per GPU-hour); or 2 × H200, **$7,200**; or an API with a zero-data-retention contract, **$500–12,500** |
| Monitoring and logs | Free tiers | *estimate* **$0–50** | *estimate* **$500+** |
| **Total** | **≈ $50–75 / month** | **≈ $550–750 / month** | **≈ $6,000–15,000 / month** |

At every size, infrastructure is a small fraction of the staff time involved. An *illustrative* example: if a lookup takes a support agent 6 minutes by hand and 1 minute with a cited answer, 2,000 questions a month save about 167 hours, roughly **$6,700 a month** at a $40/hour loaded cost. Check that assumption with the customer's own numbers.

## What still has to be built at each size

The repo today is a public demo (the race) plus a **single-user** private library (`/study`). This is an honest list of the gaps between that and each kind of customer.

| | Small business | Mid-sized | Enterprise |
|---|---|---|---|
| **Accounts** | Per-user logins instead of one shared password; collections per team | Single sign-on (OIDC with Microsoft Entra ID or Google Workspace); roles on collections | SSO plus SCIM provisioning; **permission-aware retrieval**, so a user can only be answered from documents they can open in the source system |
| **Documents** | Upload as today (PDF, Office, links, photos with OCR) | Scheduled sync from SharePoint, Google Drive or Confluence; per-team libraries | The same at scale, plus retention rules, legal hold and data residency |
| **Data store** | SQLite as today | Move to Postgres/pgvector (hooks exist) and Redis for the shared cache (supported) | HA database, backups with tested restore, encryption keys the customer controls |
| **Trust and audit** | Citations as today | An audit log of who asked what and which passages were used; usage dashboard | PII and DLP redaction before the model sees text; SOC 2 evidence; a pen test; an incident process |
| **Quality** | The existing eval and CI gates | A per-customer eval set (50 or more real questions with answers) run in CI before every release, using `tests/test_agent.py` and the eval scripts | The same, plus monitoring of live refusal and "best guess" rates, and a human-review queue |
| **Effort** *(estimate, one experienced engineer)* | **1–2 weeks** | **4–8 weeks** | **3–6 months**, with a small team and the customer's security team |

Three things are already in place at every size: the evidence-first agent, the fact-check, injection stripping, the upload hardening (type check by content, a separate parse process with time limits, SSRF guard), and the measured eval with its CI gate. Those are usually the hard part. The gaps above are well-understood engineering.

## Choosing the model

- **Default: gpt-oss-120b on Groq.** Apache 2.0, fast (the demo's answers take about 1 second), and the cheapest per question here. Production traffic needs Groq's paid Developer tier; the free tier's per-minute and daily token caps fit a demo, not a company.
- **Data can't leave the company: self-host the same model.** gpt-oss-120b fits on one 80 GB GPU, and the app speaks the OpenAI-compatible API that vLLM, llama.cpp and Ollama serve. Switching is a base-URL change with no code changes, and the same model means the same eval results. gpt-oss-20b runs on a 16 GB machine for small, private on-premises setups.
- **Fallbacks:** the study app already chains Groq → Groq's smaller model → an optional Gemini or local model → showing the best passages. A business deployment should keep a chain like that, so an outage at one provider doesn't stop answers.

## How to sell it

- **Price on value, not cost.** A model cost of $0.001 per question means almost any per-seat price ($10–30 per user per month is typical for knowledge assistants) or per-workspace price leaves a healthy margin. *Estimate*; check against current competitors before quoting.
- **Lead with the race.** Put the customer's own trap in front of a plain chatbot and DualSight: a superseded contract, an expired promotion, an overbilled invoice. Then show the citation and the refusal. [demo-guide.md](demo-guide.md) has a five-minute script.
- **Report cost per correct answer.** The app's scoreboard already ranks the contenders that way. It is the honest comparison, because the cheapest answer that's wrong is the most expensive one.

## Sources (checked 9 December 2026)

- Groq model pages: [gpt-oss-120b](https://console.groq.com/docs/model/openai/gpt-oss-120b) ($0.33 in, $0.71 out per 1M), [gpt-oss-20b](https://console.groq.com/docs/model/openai/gpt-oss-20b) ($0.17 in, $0.36 out); [rate limits](https://console.groq.com/docs/rate-limits)
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing): Gemini 3.8 Flash $0.75 in, $3.75 out until 31 Dec 2026, then $1.50 in, $7.50 out; free tier available
- [Hugging Face pricing](https://huggingface.co/pricing): Spaces CPU upgrade $0.03/h ($22/month); Inference Endpoints A100 80 GB $2.50/h, H200 $5.00/h; private storage $18/TB/month beyond the included amount
- [Render pricing](https://render.com/pricing): Pro workspace $25/month; instances $25 (1 CPU, 2 GB), $85 (2 CPU, 4 GB) and $175 (4 CPU, 8 GB) per month; Postgres from $6
- [Vercel pricing](https://vercel.com/pricing): Pro $20 per developer seat per month
- Token counts per question: the live run in [agent-eval.md](agent-eval.md)
