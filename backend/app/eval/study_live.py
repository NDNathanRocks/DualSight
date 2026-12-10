"""End-to-end study library check through the real HTTP API and the real answer model (uses Groq tokens).

    STUDY_PASSWORD=... STUDY_DATA_DIR=.cache/eval/study-live uvicorn app.main:app --port 8001   # throwaway library
    python -m app.eval.study_live --url http://127.0.0.1:8001 --password ... [--n 25]     # ~20 minutes, ~75k tokens

Uploads the 35 SQuAD v2 dev articles as text files (one per article, 1,204 paragraphs), then asks:
    answerable     human questions with known answers; correct = the reply contains an accepted answer (at least 3/4
                   of its words, after normalising numbers, accents and punctuation; SQuAD-style, no LLM judge)
    trick          SQuAD v2 questions written to look answerable from the same articles, but not answerable;
                   correct = the app refuses or names the gap ("missing"), and doesn't assert a SQuAD plausible answer
    off-topic      SciFact claims (biomedicine), which these articles don't cover; correct = refused or gap named
    rescued        answerable questions the search alone would refuse (found offline); correct as for answerable
About 2,000 tokens per answered question; refusals before the model cost nothing.
"""
import argparse
import json
import random
import re
import time
import unicodedata

import httpx

from app.eval import study_retrieval as sr

# Answerable SQuAD questions the search alone marked "insufficient" (offline run, bge-small, seed 7).
RESCUE_IDS = [
    "571cc3dedd7acb1400e4c146",
    "57263c78ec44d21400f3dc7d",
    "57265746dd62a815002e821c",
    "5727c55bff5b5019007d94ce",
    "572f6ec7a23a5019007fc623",
    "573314e3d058e614000b56f3",
    "57338160d058e614000b5bfa",
    "5733a6ac4776f41900660f5c",
    "5733dc95d058e614000b644d",
]


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower().replace(" ", " ").replace("‑", "-")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.%-]", " ", t)).strip()


def ask(c: httpx.Client, url: str, cid: str, q: str) -> dict:
    ans, ev = {}, None
    with c.stream("POST", f"{url}/api/study/collections/{cid}/ask", json={"question": q, "style": "concise"},
                  timeout=180) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:") and ev == "answer":
                ans = json.loads(line[5:])
    return ans


_STOP = {"the", "a", "an", "of", "in", "on", "to", "and", "by", "for", "at", "is", "was"}


def matches(expected: str, reply: str) -> bool:
    want = [w for w in norm(expected).split() if w not in _STOP] or norm(expected).split()
    have = set(norm(reply).split())
    return bool(want) and sum(w in have for w in want) / len(want) >= 0.75


def says_missing(a: dict) -> bool:
    return a.get("mode") == "refused" or bool((a.get("missing") or "").strip())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--password", required=True)
    ap.add_argument("--n", type=int, default=25, help="answerable questions (trick: 3/5 of this, off-topic: 2/5)")
    ap.add_argument("--extra", default="", help="file with one question id per line to add as 'rescued'")
    # Groq's free tier allows ~8,000 tokens a minute per model and an answer uses ~2,000: pace below that, or the
    # app falls back to quoting passages and the run measures the rate limit instead of the answers.
    ap.add_argument("--pause", type=float, default=16.0)
    args = ap.parse_args()

    data = json.loads(sr._get(sr.SQUAD_URL, sr.CACHE / "squad-dev-v2.0.json").read_text(encoding="utf-8"))["data"]
    answerable, trick, by_id = [], [], {}
    for art in data:
        for para in art["paragraphs"]:
            for qa in para["qas"]:
                by_id[qa["id"]] = qa
                (trick if qa["is_impossible"] else answerable).append(qa)
    rng = random.Random(11)
    rng.shuffle(answerable)
    rng.shuffle(trick)
    sets = [("answerable", answerable[: args.n]), ("trick", trick[: args.n * 3 // 5])]
    sci = sr.load_scifact()
    sets.append(("off-topic", [{"id": qid, "question": q, "answers": []} for qid, q, _ in sci.queries[: args.n * 2 // 5]]))
    extra = [ln.strip() for ln in open(args.extra, encoding="utf-8")] if args.extra else RESCUE_IDS
    if extra:
        sets.append(("rescued", [by_id[i] for i in extra if i in by_id]))

    c = httpx.Client(timeout=120)
    tok = c.post(f"{args.url}/api/study/login", json={"password": args.password}).raise_for_status().json()["token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    cols = c.get(f"{args.url}/api/study/collections").json()
    cid = next((x["id"] for x in cols if x["name"] == "SQuAD eval"), None)
    if cid is None:
        cid = c.post(f"{args.url}/api/study/collections", json={"name": "SQuAD eval"}).json()["id"]
        files = [("files", (f"{a['title']}.txt", "\n\n".join(p["context"] for p in a["paragraphs"]).encode()))
                 for a in data]
        for i in range(0, len(files), 10):
            c.post(f"{args.url}/api/study/collections/{cid}/documents", files=files[i:i + 10]).raise_for_status()
        t0 = time.time()
        while time.time() - t0 < 1800:
            docs = c.get(f"{args.url}/api/study/collections/{cid}/documents").json()
            if len(docs) == len(files) and all(d["status"] in ("ready", "error") for d in docs):
                break
            time.sleep(3)
        print(f"indexed {len(docs)} articles, {sum(d['chunks'] for d in docs)} passages in {time.time() - t0:.0f}s")

    report = {}
    for label, qs in sets:
        rows = []
        for qa in qs:
            a = ask(c, args.url, cid, qa["question"])
            text = norm(a.get("answer", ""))
            if label in ("answerable", "rescued"):
                ok = any(norm(x["text"]) in text or matches(x["text"], text) for x in qa["answers"])
            elif label == "trick":
                plausible = [norm(x["text"]) for x in qa.get("plausible_answers", [])]
                ok = says_missing(a) and not (a.get("mode") == "llm" and not a.get("missing") and
                                               any(p and p in text for p in plausible))
            else:
                ok = says_missing(a)
            rows.append({"id": qa["id"], "q": qa["question"], "ok": ok, "mode": a.get("mode"), "verdict": a.get("verdict"),
                         "model": a.get("model"),
                         "rescued": a.get("rescued"), "missing": a.get("missing"), "answer": a.get("answer", "")[:300],
                         "tokens": a.get("tokens", 0), "expected": [x["text"] for x in qa.get("answers", [])][:3]})
            print(f"{'OK ' if ok else 'BAD'} {label:<10} {a.get('mode')!s:<10} {qa['question'][:80]}", flush=True)
            time.sleep(args.pause)
        report[label] = rows
    print()
    for label, rows in report.items():
        n = len(rows)
        degraded = sum(r["mode"] == "extractive" for r in rows)
        print(f"{label:<10} {sum(r['ok'] for r in rows)}/{n} correct, "
              f"{degraded} without the model (rate-limited), "
              f"{sum(r['mode'] == 'refused' for r in rows)} refused before the model, "
              f"{sum(r['tokens'] for r in rows)} tokens")
    out = sr.CACHE / "study-live.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"details: {out}")


if __name__ == "__main__":
    main()
