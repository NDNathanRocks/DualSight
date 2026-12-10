# Lessons

What failed, what surprised me, and what I'd do differently. Newest first.

## The study library (2026-12)

- **"Short question" is not "follow-up question".** The first version treated any question with under five content words as a follow-up and glued the previous question onto it, so "What is the boiling point of ethanol?" after a respiration question searched for respiration and got a muddled "partly covered" answer instead of a clean refusal. Only questions that lean on the last one (pronouns, "and…", "why…") now inherit its topic, with a test for both kinds.
- **Citation ids look like numbers to a fact-checker.** The grounding check flagged "$2" because the answer's `[doc_9a2d…#2]` markers contain digits. Strip citation markers before checking figures.
- **A login token can leak the password.** Signing tokens with a fast hash of the password would let anyone holding a token guess the password offline at hash speed. The signing key now comes from scrypt.
- **Free hosting means durable storage is the hard part,** not compute. The free Space has plenty of RAM for OCR, but its disk is wiped on restart; a private dataset repo gives versioned storage for free, and the app refuses to start if that repo is public.

## The DualSight Agent (2026-12)

**Writing the eval first changed the design.** The 52 questions were written before any agent code. The first version of the agent *lost* to the plain pipeline: 0.45 full-evidence rate against 0.70 on the development domains. It searched clue by clue and handed the model only what those searches found, which threw away passages the pipeline's whole-question search had already got right. The fix was structural, not a tuning knob: round 1 always includes the pipeline's own search, and the evidence set keeps those passages. Without the eval I'd have shipped a more elaborate system that was worse.

**"Relevant" isn't "sufficient", and cosine similarity can't tell them apart.** A question about the 2023 rent cap retrieves the 2025 bulletin with high similarity. A question about Helix's late fees retrieves Northwind's late-fee clause. What helped was treating years and codes as hard constraints and checking that the passage is about the named thing. What didn't: lowering or raising the coverage threshold. A sweep from 0.5 to 0.6 barely moved any metric, which says the threshold was never the problem.

**Near misses are still the agent's weak spot, and the eval shows it.** On held-out domains it flagged only 1 of 4 near-miss questions. Every word of "What is Northwind's Managed Database fee?" appears in the SLA, just never as a fee for that service. Bag-of-words coverage can't see that; it needs the anchor and the asked-for attribute bound together in one sentence. I've documented it rather than patched it with a rule tuned on those four questions.

**The cross-encoder was better and I still left it off.** It improved gap detection and halved needless "best guess" labels. It also costs about 175 MB of RAM, and the hosted backend runs in 512 MB next to the embedding model. A model you can't deploy doesn't improve the product. It's one environment variable away for anyone with a bigger box.

**Deterministic first, LLM second.** Clue extraction and the sufficiency check use no LLM calls. On Groq's free tier, where one three-way race already uses most of the per-minute token budget, an extra judge call per round would have pushed questions into the simulator fallback and wrecked the comparison. It also means the agent's search is tested in CI and behaves identically in demo mode.

**Thresholds were chosen on two domains and tested on the other two.** Travel and tenancy were the development set; nutrition and B2B were only run after the design was frozen. The agent did *better* on the held-out pair (0.95 vs 0.80 full evidence), which is reassuring, and *worse* at spotting unanswerable questions there (0.50 vs 0.83), which is the honest caveat.

**What I'd do differently:** start the eval with a few dozen near-miss unanswerable questions, not six. They are the cases that separate a careful analyst from a search engine, and they were the hardest to write.

## Earlier (2026-10)

- **A live test found a real bug the demo had hidden.** The invoice card had no field for the approved payout, and the simulator happened to write that figure into a line item, so demo mode always passed. A live run against Groq exposed it (1 correct in 4). Lesson: a simulator that is too helpful is a test you can't fail.
- **The deployed site wasn't live for weeks.** It asked Groq for models current keys can't access, and every visitor silently got the simulator. Now `/api/config` and the **Live/Simulated** marker on each reply make that state visible.
- **The semantic cache needed a figure guard.** Changing one number in a long prompt leaves cosine similarity at 0.997 or more. No threshold fixes that; checking that the numbers match does.
