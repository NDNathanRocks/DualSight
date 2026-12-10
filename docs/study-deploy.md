# Your study library, online and free

The study library (`/study`) is a private app on top of the DualSight Agent. You upload your course material (PDFs,
Word, PowerPoint, Excel, text and Markdown, web pages, or phone photos of pages) and ask questions about it. Answers
come only from your documents, every claim links to the passage it came from, and when the answer isn't in your
notes it says so instead of guessing. It also writes flashcards from your documents and schedules reviews.

This guide puts it online for **$0**, reachable from your phone and laptop, with your library surviving restarts.

## What happens to your files (nothing is trained)

No model is trained or fine-tuned on your documents, and there are no weights of yours to upload. When you add a file:

1. The file itself is saved (on the Space, copied to your private Hugging Face dataset repo).
2. Its text is read out (OCR for photos and scans) and split into short passages.
3. Each passage gets a search vector from a small, fixed embedding model (`bge-small-en-v1.5`, built into the image).

When you ask a question, the app searches those passages and sends only the few best ones to the answer model
(Groq's `gpt-oss-120b`) to write a cited answer. So a new upload is searchable as soon as it shows **ready**,
usually within seconds, and deleting a file removes it from every future answer. Getting a better answer model
later is a one-line setting (`GROQ_HEAVY_MODEL`), with no retraining.

| You upload | How it's read |
|---|---|
| PDF | Its text layer; pages without one (scans) are read with OCR, up to 80 pages |
| Word (.docx), PowerPoint (.pptx, including speaker notes), Excel (.xlsx) | Text, headings, tables, slides and sheets |
| Photos and scans: JPG, PNG, HEIC (iPhone), WEBP, TIFF (every page), GIF, BMP | OCR |
| Text, Markdown, CSV, web pages (.html or a link) | As text |

Old Office formats (.doc, .ppt, .xls) and RTF are refused with a message to save as DOCX or PDF first.

| Piece | Free service | What it does |
|---|---|---|
| Backend (API, parsing, OCR, search) | **Hugging Face Space** (Docker, CPU basic) | 2 vCPU and 16 GB RAM, enough for OCR and embeddings |
| Storage | **Private Hugging Face dataset repo** | Your library database and files, versioned: every sync is a commit you can roll back |
| Answers and flashcards | **Groq** free API key (plus optional **Gemini** free key as backup) | Writes the answer from the passages the search found |
| Frontend | Your existing **Vercel** deployment, at `/study` | Installable on your phone's home screen |

Parsing, OCR, embeddings and search all run inside your Space; no paid API is involved.

## Before you start: the honest limits

- **The free Space sleeps after 48 hours without visits.** The first request after that wakes it up, which takes
  about a minute; the app tells you to retry. Use it daily and it stays awake.
- **Groq's free tier has a daily token cap.** When it runs out the app falls back to Gemini if you configured it,
  and otherwise shows the most relevant passages from your notes (clearly labelled) instead of failing. A typical
  question uses about 1,000 to 2,000 tokens.
- **Your text is sent to the LLM provider** (Groq, and Gemini if configured) to write the answer: only the few
  passages relevant to each question, never whole documents. Read their data policies if your material is
  sensitive. Google's free Gemini tier may use inputs to improve its products. For fully local answers, see "Local
  model" below.
- **One user.** This is your library behind one password, not a multi-user product.
- **Free tiers change.** The limits above were current when this was written (December 2026).

## 1. Accounts and keys (5 minutes)

1. **Groq:** create a key at <https://console.groq.com/keys>.
2. **Hugging Face:** sign up at <https://huggingface.co>. Then create a **fine-grained access token**
   (Settings → Access Tokens) with **write** access to the one dataset repo you'll use, for example
   `yourname/study-library`. The app creates the repo as **private** on first start, and refuses to start if the
   repo turns out to be public.
3. *(Optional)* **Gemini backup:** get a free key at <https://aistudio.google.com/apikey>.
4. Pick a **password** of 10 or more characters. A passphrase is easiest to type on a phone.

## 2. Create the Space (10 minutes)

1. Go to <https://huggingface.co/new-space>, choose **Docker → Blank**, hardware **CPU basic (free)**, visibility
   **Public**.

   > Why public: a private Space's URL needs a Hugging Face login, so your Vercel frontend couldn't call it. Public
   > only exposes the *code* (the same code as this repo) and a login screen. Your documents live in the **private
   > dataset repo**, your keys are Space **secrets** (never visible), and every API route except `/status` and
   > `/login` needs your password's token.

2. Push the backend into the Space repo. From this repo's root (Git Bash on Windows):

   ```bash
   git clone https://huggingface.co/spaces/<you>/<space> ../study-space
   scripts/prepare-study-space.sh ../study-space
   cd ../study-space && git add -A && git commit -m "Study library backend" && git push
   ```

   The script copies `backend/app`, `backend/data`, `pyproject.toml`, the `Dockerfile` and `.dockerignore`, and
   writes the Space's `README.md` header (`sdk: docker`, `app_port: 8000`). It never copies `.env`, virtualenvs or
   your local library. Pushing asks for your Hugging Face username and an access token with write access to the
   Space. Run the same three commands again whenever you pull updates to this repo.

3. In the Space's **Settings → Variables and secrets**, add these as **secrets**:

   | Name | Value |
   |---|---|
   | `STUDY_PASSWORD` | your password |
   | `GROQ_API_KEY` | your Groq key |
   | `STUDY_HF_REPO` | `yourname/study-library` |
   | `STUDY_HF_TOKEN` | the fine-grained write token |
   | `STUDY_FALLBACK_API_KEY` | *(optional)* your Gemini key |

   And these as **variables**:

   | Name | Value |
   |---|---|
   | `HF_HUB_OFFLINE` | `0` (the image defaults to offline; storage sync needs the network) |
   | `CORS_ORIGINS` | your Vercel URL, e.g. `https://your-app.vercel.app` |
   | `TRUST_PROXY` | `1` |
   | `STUDY_FALLBACK_BASE_URL` | *(optional)* `https://generativelanguage.googleapis.com/v1beta/openai/` |
   | `STUDY_FALLBACK_MODEL` | *(optional)* a current Gemini Flash model id, e.g. `gemini-3.8-flash` (free tier as of December 2026) |

4. The Space builds (about 5 minutes the first time). Check
   `https://<you>-<space>.hf.space/api/study/status` returns `{"enabled": true}`.

## 3. Point the frontend at it

In Vercel → your project → Settings → Environment Variables, add

```
NEXT_PUBLIC_STUDY_API_URL=https://<you>-<space>.hf.space
```

and redeploy (the value is baked in at build time, and also added to the page's Content-Security-Policy; it also
makes the race's header show a **Your documents** link). Open
`https://your-app.vercel.app/study`, sign in, and on your phone use **Add to Home Screen** to get an app icon.

## How your data is kept safe

- **Password and tokens:** signing in returns a token that lasts 30 days on that device, signed with a key derived
  from your password with scrypt. Changing `STUDY_PASSWORD` signs out every device. Wrong passwords are throttled
  (8 tries per 15 minutes per network, and at most 60 across all unknown networks; networks you've signed in from
  in the last 30 days are never locked out by other people's failures).
- **Storage:** SQLite on the Space's disk, copied to your private dataset repo within about 20 seconds of any change
  and on shutdown, then restored on startup. The dataset's commit history lets you roll back a mistake. Download
  everything at any time from the dataset page.
- **Uploads** are checked by content (not file extension), limited to 25 MB and 400 pages, and parsed in a separate
  process with a timeout, so a broken or hostile file can't take the server down. Old `.doc/.ppt/.xls` files are
  rejected with a message telling you to save as the modern format.
- **Links** you add are fetched with a guard that refuses private and internal addresses, including after redirects.
- **Prompt injection:** sentences in your documents that try to instruct the AI ("ignore previous instructions…")
  are removed when the document is indexed, and the Library shows how many were removed. The model is also told to
  treat passages as untrusted text.
- **Original files** are served back only to you, as downloads or plain text, never as a live web page.

## Local model (optional, fully offline answers)

Run any OpenAI-compatible local server and point the fallback at it. With [Ollama](https://ollama.com):

```bash
ollama pull gpt-oss:20b     # ~13 GB download; needs a machine with 16 GB+ RAM
STUDY_FALLBACK_BASE_URL=http://localhost:11434/v1 STUDY_FALLBACK_MODEL=gpt-oss:20b STUDY_FALLBACK_API_KEY=ollama
```

Leave `GROQ_API_KEY` unset as well, and no text leaves your machine. This works when you run the backend on your
own computer; a free Space can't reach a model on your laptop.

## Running it on your own computer instead

```bash
cd backend
STUDY_PASSWORD="a long passphrase" uvicorn app.main:app --port 8000
cd ../frontend && npm run dev     # open http://localhost:3000/study
```

The library lives in `backend/.study/` (gitignored). Back it up by copying that folder.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Can't reach your study server" | The Space is asleep or building. Wait a minute and retry. |
| Answers say "AI busy: showing passages" | Groq's free quota is used up for now. Add the Gemini fallback, or wait. |
| Space fails to start with "STUDY_HF_REPO needs network access" | Set the `HF_HUB_OFFLINE=0` variable. |
| Space fails with "the dataset repo is public" | Make the dataset private in its settings. The app will not store your notes in a public repo. |
| A scanned PDF has few passages | OCR reads up to 80 pages per document. Split very long scans. |
| Browser blocks requests (CORS) | `CORS_ORIGINS` on the Space must exactly match your frontend's origin. |
