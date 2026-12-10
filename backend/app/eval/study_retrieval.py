"""Study-library retrieval benchmark on large public corpora, the scale real course material reaches.

    python -m app.eval.study_retrieval [--embedders a,b] [--rerankers x,y] [--evidence "embedder|reranker,..."]

Results and the decisions they led to: docs/study-retrieval-eval.md. The full embedder sweep is slow on CPU (bge-base
takes ~12 minutes to embed SciFact); pass --embedders to run a subset.

Datasets (downloaded once into backend/.cache/eval, which git ignores):
    SciFact (BEIR)   5,183 science abstracts, 300 test claims with human relevance labels. Paraphrase-heavy.
    SQuAD v2 dev     every paragraph of the 35 dev articles (~1,200), 300 sampled answerable human questions.

Documents go through the study app's own chunker, so the numbers describe what the app would retrieve. Metrics are
per document (a hit is any chunk of a relevant document): recall@1, recall@5, MRR@10 and nDCG@10 (SciFact's
standard metric, comparable with published BEIR numbers), plus "evidence recall": whether a relevant document is
among the passages the study agent actually hands to the answer model.
"""
import argparse
import hashlib
import io
import json
import math
import random
import statistics
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np

from app.config import BACKEND_DIR
from app.rag.corpus import Chunk
from app.rag.hybrid import HybridRetriever
from app.rag.vector_index import LocalVectorIndex
from app.study.ingest import chunk_sections

CACHE = BACKEND_DIR / ".cache" / "eval"
SCIFACT_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"
SQUAD_URL = "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json"
BGE_Q = "Represent this sentence for searching relevant passages: "

# name -> (query prefix, document prefix). Prefixes are each model card's documented retrieval prompts.
EMBEDDERS: dict[str, tuple[str, str]] = {
    "BAAI/bge-small-en-v1.5": ("", ""),  # what the app shipped with: no query instruction
    "BAAI/bge-small-en-v1.5+q": (BGE_Q, ""),
    "BAAI/bge-base-en-v1.5+q": (BGE_Q, ""),
    "snowflake/snowflake-arctic-embed-m+q": (BGE_Q, ""),
    "nomic-ai/nomic-embed-text-v1.5": ("search_query: ", "search_document: "),
    "google/embeddinggemma-300m": ("task: search result | query: ", "title: none | text: "),
    "ibm-granite/granite-embedding-small-english-r2": ("", ""),
}
RERANKERS = [  # CPU-sized; larger cross-encoders take seconds per question on a 2-vCPU host
    "Xenova/ms-marco-MiniLM-L-6-v2",
    "Xenova/ms-marco-MiniLM-L-12-v2",
]
POOL = 30  # candidates handed to the reranker


@dataclass
class Dataset:
    name: str
    chunks: list[Chunk]
    queries: list[tuple[str, str, set[str]]]  # (id, text, relevant doc ids)


# ---- data ------------------------------------------------------------------------------------------------------
def _get(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        r = httpx.get(url, timeout=120, follow_redirects=True)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def _chunks(docs: list[tuple[str, str, str]]) -> list[Chunk]:
    out = []
    for doc_id, title, text in docs:
        for i, (_page, section, body) in enumerate(chunk_sections(title, [{"page": None, "heading": title, "text": text}])):
            out.append(Chunk(f"{doc_id}#{i}", doc_id, title, section, body))
    return out


def load_scifact() -> Dataset:
    z = zipfile.ZipFile(_get(SCIFACT_URL, CACHE / "scifact.zip"))
    root = "scifact/"
    docs = []
    for line in io.TextIOWrapper(z.open(root + "corpus.jsonl"), encoding="utf-8"):
        d = json.loads(line)
        docs.append((d["_id"], d.get("title") or "Abstract", d["text"]))
    qtext = {}
    for line in io.TextIOWrapper(z.open(root + "queries.jsonl"), encoding="utf-8"):
        d = json.loads(line)
        qtext[d["_id"]] = d["text"]
    rel: dict[str, set[str]] = {}
    for i, line in enumerate(io.TextIOWrapper(z.open(root + "qrels/test.tsv"), encoding="utf-8")):
        if i == 0:
            continue
        qid, did, score = line.rstrip("\n").split("\t")
        if int(score) > 0:
            rel.setdefault(qid, set()).add(did)
    queries = [(q, qtext[q], ds) for q, ds in sorted(rel.items())]
    return Dataset("SciFact", _chunks(docs), queries)


def load_squad(n: int = 300, seed: int = 7) -> Dataset:
    data = json.loads(_get(SQUAD_URL, CACHE / "squad-dev-v2.0.json").read_text(encoding="utf-8"))["data"]
    docs, qs = [], []
    for a, art in enumerate(data):
        title = art["title"].replace("_", " ")
        for p, para in enumerate(art["paragraphs"]):
            did = f"a{a}p{p}"
            docs.append((did, title, para["context"]))
            qs.extend((qa["id"], qa["question"], {did}) for qa in para["qas"] if not qa["is_impossible"])
    random.Random(seed).shuffle(qs)
    return Dataset("SQuAD v2 dev", _chunks(docs), sorted(qs[:n]))


# ---- models ----------------------------------------------------------------------------------------------------
class PrefixedEmbedder:
    """FastEmbed model with the query prefix applied to everything embedded at query time."""

    def __init__(self, spec: str, threads: int | None = None):
        from fastembed import TextEmbedding

        self.spec = spec
        self.model_name = spec.split("+")[0]
        self.qp, self.dp = EMBEDDERS[spec]
        self._m = TextEmbedding(model_name=self.model_name, threads=threads)

    def _run(self, texts: list[str]) -> np.ndarray:
        v = np.array(list(self._m.embed(texts, batch_size=64)), dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)

    def embed(self, texts: list[str]) -> np.ndarray:
        return self._run([self.qp + t for t in texts])

    def embed_docs(self, texts: list[str]) -> np.ndarray:
        return self._run([self.dp + t for t in texts])


def doc_vectors(ds: Dataset, emb: PrefixedEmbedder) -> np.ndarray:
    key = hashlib.sha1(f"{ds.name}|{emb.model_name}|{emb.dp}|{len(ds.chunks)}".encode()).hexdigest()[:16]
    path = CACHE / f"vecs-{key}.npy"
    if path.exists():
        return np.load(path)
    vecs = emb.embed_docs([c.text for c in ds.chunks])
    np.save(path, vecs)
    return vecs


# ---- metrics ---------------------------------------------------------------------------------------------------
def doc_ranking(chunk_ids: list[int], chunks: list[Chunk]) -> list[str]:
    return list(dict.fromkeys(chunks[i].doc_id for i in chunk_ids))


def scores(ranked: list[str], rel: set[str]) -> dict[str, float]:
    rr = next((1 / (i + 1) for i, d in enumerate(ranked[:10]) if d in rel), 0.0)
    dcg = sum(1 / math.log2(i + 2) for i, d in enumerate(ranked[:10]) if d in rel)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(rel), 10)))
    return {
        "r@1": float(any(d in rel for d in ranked[:1])),
        "r@5": float(any(d in rel for d in ranked[:5])),
        "mrr@10": rr,
        "ndcg@10": dcg / idcg,
    }


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {k: statistics.fmean(r[k] for r in rows) for k in rows[0]}


def run_config(ds: Dataset, retriever: HybridRetriever, reranker=None, pool: int = POOL) -> tuple[dict, float]:
    rows, times = [], []
    for _qid, q, rel in ds.queries:
        t = time.perf_counter()
        hits = retriever.retrieve(q, k=pool, candidates=pool, mode="hybrid")
        idx = [retriever._pos[h.chunk.chunk_id] for h in hits]
        if reranker is not None:
            s = reranker.rerank(q, [ds.chunks[i].text for i in idx])
            idx = [i for _, i in sorted(zip(s, idx, strict=True), key=lambda p: -p[0])]
        times.append(time.perf_counter() - t)
        rows.append(scores(doc_ranking(idx, ds.chunks), rel))
    return mean(rows), statistics.median(times) * 1000


def evidence_recall(ds: Dataset, retriever: HybridRetriever, vecs: np.ndarray, emb, reranker=None) -> float:
    """Share of questions where a relevant document reaches the answer model, through the study agent itself."""
    from app.agent.search import AgentSearch

    rt = SimpleNamespace(chunks=ds.chunks, retriever=retriever, vecs=vecs, pages={})
    hits = 0
    for _qid, q, rel in ds.queries:
        search = AgentSearch(rt, emb, reranker)
        st = search.start(q)
        while st.verdict == "searching":
            search.step(st)
        got = {ds.chunks[i].doc_id for i, _ in search.evidence(st)}
        hits += bool(got & rel)
    return hits / len(ds.queries)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--embedders", default=",".join(EMBEDDERS))
    ap.add_argument("--rerankers", default=",".join(RERANKERS))
    ap.add_argument("--rerank-on", default="", help="embedder the rerankers sit on (default: the best one)")
    ap.add_argument("--evidence", default="", help="comma list of embedder|reranker pairs for the agent evidence check")
    args = ap.parse_args()

    from fastembed.rerank.cross_encoder import TextCrossEncoder

    datasets = [load_scifact(), load_squad()]
    lines = ["# Study library retrieval on large corpora", "", __doc__.split("\n\n", 2)[2].strip(), ""]
    for ds in datasets:
        print(f"{ds.name}: {len(ds.chunks)} chunks, {len(ds.queries)} questions", flush=True)
    results: dict[str, dict] = {}
    retrievers: dict[tuple[str, str], tuple] = {}

    def table(title: str, rows: list[tuple[str, dict[str, dict], dict[str, float]]]) -> None:
        lines.extend([f"### {title}", "", "| Configuration | " + " | ".join(
            f"{d.name} {m}" for d in datasets for m in ("R@1", "R@5", "nDCG@10")) + " | Median ms/question |",
            "|---|" + "---:|" * (3 * len(datasets) + 1)])
        for label, per, ms in rows:
            cells = [f"{per[d.name]['r@1']:.3f} | {per[d.name]['r@5']:.3f} | {per[d.name]['ndcg@10']:.3f}" for d in datasets]
            lines.append(f"| {label} | " + " | ".join(cells) + f" | {max(ms.values()):.0f} |")
        lines.append("")

    emb_rows = []
    for spec in args.embedders.split(","):
        emb = PrefixedEmbedder(spec)
        per, ms = {}, {}
        for ds in datasets:
            t = time.perf_counter()
            vecs = doc_vectors(ds, emb)
            r = HybridRetriever(ds.chunks, emb, LocalVectorIndex(vecs))
            r._pos = {c.chunk_id: i for i, c in enumerate(ds.chunks)}
            retrievers[(spec, ds.name)] = (r, vecs, emb)
            per[ds.name], ms[ds.name] = run_config(ds, r)
            print(f"  {spec:<50} {ds.name:<14} ndcg@10={per[ds.name]['ndcg@10']:.3f} r@5={per[ds.name]['r@5']:.3f}"
                  f" ({time.perf_counter() - t:.0f}s)", flush=True)
        emb_rows.append((spec, per, ms))
        results[spec] = per
    table("Embedding model (hybrid: BM25 + dense, RRF)", emb_rows)

    base = args.rerank_on or max(results, key=lambda s: sum(results[s][d.name]["ndcg@10"] for d in datasets))
    rr_rows = [(f"{base}, no reranker", results[base], {d.name: 0.0 for d in datasets})]
    rerankers = {}
    for name in [x for x in args.rerankers.split(",") if x]:
        ce = TextCrossEncoder(model_name=name, threads=2)  # a free Space has 2 vCPU
        rerankers[name] = ce

        class _CE:
            def rerank(self, q, docs, _ce=ce):
                return list(_ce.rerank(q, docs))

        per, ms = {}, {}
        for ds in datasets:
            r, _v, _e = retrievers[(base, ds.name)]
            per[ds.name], ms[ds.name] = run_config(ds, r, _CE())
            print(f"  + {name:<48} {ds.name:<14} ndcg@10={per[ds.name]['ndcg@10']:.3f} r@1={per[ds.name]['r@1']:.3f}"
                  f" {ms[ds.name]:.0f} ms", flush=True)
        rr_rows.append((f"+ {name} (top {POOL}, 2 threads)", per, ms))
        results[f"{base}+{name}"] = per
    table(f"Reranking the top {POOL} hybrid results of {base}", rr_rows)

    if args.evidence:
        from app.agent.rerank import get_reranker

        lines.extend(["### Does the right passage reach the answer model? (study agent, end to end)", "",
                      "Share of questions where a relevant document is among the passages the agent sends to the answer "
                      "model, with the mean search time per question.", "",
                      "| Configuration | " + " | ".join(d.name for d in datasets) + " |", "|---|" + "---:|" * len(datasets)])
        for pair in args.evidence.split(","):
            spec, _, rname = pair.partition("|")
            cells = []
            for ds in datasets:
                r, vecs, emb = retrievers[(spec, ds.name)]
                ce = get_reranker(rname)  # the app's own wrapper (rerank + relevance): exactly what ships
                t = time.perf_counter()
                rec = evidence_recall(ds, r, vecs, emb, ce)
                cells.append(f"{rec:.3f} ({(time.perf_counter() - t) / len(ds.queries) * 1000:.0f} ms)")
                print(f"  evidence {pair} {ds.name}: {cells[-1]}", flush=True)
            lines.append(f"| {spec}{' + ' + rname if rname else ''} | " + " | ".join(cells) + " |")
        lines.append("")

    report = "\n".join(lines)
    print(report)
    if args.out:
        Path(args.out).write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
