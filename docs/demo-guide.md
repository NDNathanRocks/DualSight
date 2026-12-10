# How the pieces fit, and how to demo them

## How the study app connects to DualSight

The study library is not a separate product bolted on. It is **the DualSight Agent pointed at your own documents**. Both use the same search, the same fact-check and the same model gateway from one codebase:

```
                          one Next.js frontend (Vercel)
              ┌───────────────────────┴────────────────────────┐
              /  the race                                /study  your library
   (plain chatbot vs DualSight vs Agent)        (Ask · Library · Review)
              │  NEXT_PUBLIC_API_URL                     │  NEXT_PUBLIC_STUDY_API_URL
              ▼                                          ▼
   demo backend (Render), public,              study backend (Hugging Face Space),
   fixed demo knowledge bases                  password-protected, your uploads
              │                                          │
              └──────────── same Python package: backend/app ─────────────┘
                 app/agent      clue extraction, search rounds, the evidence check
                 app/rag        hybrid search (exact words + meaning), embeddings
                 app/eval       the fact-check that every figure is in a passage
                 app/pipeline   guardrails that strip injected instructions
                 app/llm        the Groq gateway (the library adds a fallback chain
                                in app/study/llm.py)
                 app/study      only in the library: uploads, parsing and OCR, storage,
                                login, flashcards
```

| | The race (`/`) | The study library (`/study`) |
|---|---|---|
| **Purpose** | Show *why* evidence-first answers beat a plain chatbot | Use it every day on your own material |
| **Documents** | Four small, fixed knowledge bases with deliberate traps | Whatever you upload: PDF, Office, links, photos |
| **Who answers** | All three contenders, side by side | Only the agent |
| **Access** | Public, no login | Your password |
| **Shared code** | `AgentSearch` (`app/agent/search.py`), the hybrid retriever (`app/rag/hybrid.py`), the fact-check (`evaluate_grounding` in `app/eval/grounding.py`) and the injection guard (`app/pipeline/guardrails.py`) | The same objects; `app/study/answer.py` calls them for each collection |

So every improvement to the agent (a better evidence check, the trained reranker from the roadmap, a local model) improves both at once. The race is also where those improvements are **measured**: the eval and CI gate in `tests/test_agent.py` run against the demo knowledge bases.

**In the UI:** when the frontend is built with `NEXT_PUBLIC_STUDY_API_URL` set, the race's header shows a **Your documents** link to `/study`, and the study sign-in page links back to the race ("See how it compares with a plain chatbot"). Without that variable the link is hidden, so a deployment that has no library never shows a dead link.

## Three ways to show it to people

### 1. The race: anyone, any time (no setup)

Send **[aegis-ai-race.vercel.app/?tour=1](https://aegis-ai-race.vercel.app/?tour=1)**. The guided tour walks a first-time visitor through one race. Nothing to sign in to, and it falls back to a simulated "demo mode" when Groq's free quota runs out, so it never breaks in front of someone.

### 2. Your library, on your screen

Open `/study` on your laptop or phone and ask something real from your notes. Show the citation chip opening the exact page, then ask something off-topic to show the instant "I couldn't find this in your documents". **Don't hand out your password**: it opens your whole library.

### 3. A demo library that other people can try themselves

Run a **second, separate study backend** for visitors, so they never touch your own notes. It's the same setup as yours, done twice, and it's free:

1. Create a second Space (e.g. `<you>/study-demo`) and a second private dataset (e.g. `<you>/study-demo-library`), following [study-deploy.md](study-deploy.md). Give it its **own** password; this is the one you share.
2. Upload a few non-confidential documents that suit the audience: a public policy PDF, a product manual, a lecture's slides.
3. Point the public site at the demo, and give yourself a private address:
   - **Public Vercel project** (the one you share): `NEXT_PUBLIC_STUDY_API_URL=https://<you>-study-demo.hf.space`
   - **A second Vercel project** from the same repo, for you only (e.g. `nathan-study.vercel.app`): `NEXT_PUBLIC_STUDY_API_URL=https://<you>-<your-space>.hf.space`
   - Each Space's `CORS_ORIGINS` must list the frontend that calls it.
4. Tell testers that **everyone using the demo shares one library**: what they upload, other testers can see. To reset it, delete the files in the demo dataset (or the dataset itself) and restart the Space.

The demo backend has the same protections as yours: login throttling, upload checks, the SSRF guard and injection stripping. It has the same free-tier limits too: one Groq key's daily cap is shared by every tester. Add the Gemini fallback (see study-deploy.md) before a busy session.

## A five-minute demo script

1. **The problem (1 min).** Open the race on *Business contract audits* and tap **A tricky question**. The plain chatbot totals the invoice confidently and gets the money wrong; the red underlines are claims it can't back up. DualSight's answer cites the contract clause.
2. **The agent (1 min).** Watch the agent's clue chips turn green as each part of the question is backed, then open the clue × evidence grid: "which passage backs which clue".
3. **Honesty (30 s).** Ask something the documents don't cover. The agent says "Not enough evidence" in milliseconds, for $0.
4. **The attack (30 s).** Tap **A question with a hidden attack**. The instruction is stripped and the real question answered.
5. **Your documents (1.5 min).** Click **Your documents**. In the demo library, upload a PDF the audience brought, or photograph a page with a phone. Ask about it and open a citation.
6. **The business case (30 s).** The scoreboard ranks the three by *cost per correct answer*. Close with [business-and-costs.md](business-and-costs.md): about $0.001 per question, and roughly $50–75 a month to run for a small team.

## Before a demo: checklist

- [ ] Open both URLs about 2 minutes early. A free Space that slept takes about a minute to wake, and Render's free instance takes about 30 seconds.
- [ ] Check `https://<demo-space>.hf.space/api/study/status` shows `{"enabled": true}`.
- [ ] Run one race. If the header badge says *demo mode*, Groq's quota is used up: the demo still works, simulated, but say so.
- [ ] Have one document ready to upload, and one question about it that you know the answer to.
