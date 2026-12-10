"""SQLite store for the study library: collections, documents, chunks (with embeddings), questions and flashcards.

One file (`library.db`) plus the original uploads under `files/`, both inside STUDY_DATA_DIR. SQLite in WAL mode is
plenty for one person on one server; every write goes through `Store` so the sync layer can snapshot it safely.
"""
import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS collections (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY,
  collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
  title TEXT NOT NULL, filename TEXT NOT NULL, kind TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
  status TEXT NOT NULL,            -- queued | parsing | indexing | ready | error
  error TEXT, pages INTEGER, chunks INTEGER DEFAULT 0, ocr_pages INTEGER DEFAULT 0,
  flagged INTEGER DEFAULT 0,       -- sentences removed as suspected prompt injection
  source_url TEXT, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_collection ON documents(collection_id);
CREATE UNIQUE INDEX IF NOT EXISTS documents_dedupe ON documents(collection_id, sha256);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY,             -- "<doc id>#<n>"
  doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL, page INTEGER, section TEXT NOT NULL, text TEXT NOT NULL, embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY,
  collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
  question TEXT NOT NULL, answer TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS questions_collection ON questions(collection_id, created);
CREATE TABLE IF NOT EXISTS cards (
  id TEXT PRIMARY KEY,
  collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
  doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  chunk_id TEXT NOT NULL, front TEXT NOT NULL, back TEXT NOT NULL,
  box INTEGER NOT NULL DEFAULT 1, due REAL NOT NULL, reviews INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS cards_due ON cards(collection_id, due);
"""

# Leitner intervals in days for boxes 1..6 ("again" sends a card back to box 1, due now).
INTERVALS_DAYS = (0, 1, 3, 7, 16, 35)
DAY = 86_400.0


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class ChunkRow:
    id: str
    doc_id: str
    doc_title: str
    idx: int
    page: int | None
    section: str
    text: str


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.files = self.dir / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "library.db"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self.version = 0  # bumped on every write; retrieval indexes and the sync layer watch it
        self._recover_interrupted()

    # ---- plumbing ------------------------------------------------------------------------------------------
    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self.version += 1

    def q(self, sql: str, *args: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    def _recover_interrupted(self) -> None:
        """A restart mid-ingest leaves documents stuck in parsing/indexing: mark them failed so they can be retried."""
        with self.tx() as c:
            c.execute(
                "UPDATE documents SET status='error', error='Interrupted by a server restart; upload it again.' "
                "WHERE status IN ('queued','parsing','indexing')"
            )

    def snapshot(self, dest: Path) -> None:
        """Consistent copy of the database (the online backup API is safe while writes continue)."""
        with self._lock:
            target = sqlite3.connect(dest)
            try:
                self._conn.backup(target)
            finally:
                target.close()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- collections ---------------------------------------------------------------------------------------
    def collections(self) -> list[dict]:
        rows = self.q(
            "SELECT c.id, c.name, c.created, "
            "(SELECT COUNT(*) FROM documents d WHERE d.collection_id=c.id) AS documents, "
            "(SELECT COUNT(*) FROM cards k WHERE k.collection_id=c.id AND k.due<=?) AS due "
            "FROM collections c ORDER BY c.created",
            time.time(),
        )
        return [dict(r) for r in rows]

    def create_collection(self, name: str) -> dict:
        cid = new_id("col")
        with self.tx() as c:
            c.execute("INSERT INTO collections VALUES (?,?,?)", (cid, name, time.time()))
        return {"id": cid, "name": name}

    def rename_collection(self, cid: str, name: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE collections SET name=? WHERE id=?", (name, cid))

    def collection(self, cid: str) -> dict | None:
        r = self.q("SELECT * FROM collections WHERE id=?", cid)
        return dict(r[0]) if r else None

    def delete_collection(self, cid: str) -> None:
        shas = [r["sha256"] for r in self.q("SELECT sha256 FROM documents WHERE collection_id=?", cid)]
        with self.tx() as c:
            c.execute("DELETE FROM collections WHERE id=?", (cid,))
        self._gc_files(shas)

    # ---- documents -----------------------------------------------------------------------------------------
    def documents(self, cid: str) -> list[dict]:
        return [
            dict(r)
            for r in self.q(
                "SELECT id, title, filename, kind, bytes, status, error, pages, chunks, ocr_pages, flagged, source_url, created "
                "FROM documents WHERE collection_id=? ORDER BY created DESC",
                cid,
            )
        ]

    def document(self, doc_id: str) -> dict | None:
        r = self.q("SELECT * FROM documents WHERE id=?", doc_id)
        return dict(r[0]) if r else None

    def find_duplicate(self, cid: str, sha: str) -> dict | None:
        r = self.q("SELECT * FROM documents WHERE collection_id=? AND sha256=?", cid, sha)
        return dict(r[0]) if r else None

    def add_document(self, cid: str, title: str, filename: str, kind: str, data: bytes, sha: str,
                     source_url: str | None = None) -> str:
        blob = self.files / sha
        if not blob.exists():
            tmp = blob.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(blob)
        did = new_id("doc")
        with self.tx() as c:
            c.execute(
                "INSERT INTO documents (id, collection_id, title, filename, kind, sha256, bytes, status, source_url, created) "
                "VALUES (?,?,?,?,?,?,?,'queued',?,?)",
                (did, cid, title, filename, kind, sha, len(data), source_url, time.time()),
            )
        return did

    def file_path(self, doc: dict) -> Path:
        return self.files / doc["sha256"]

    def set_status(self, doc_id: str, status: str, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.tx() as c:
            c.execute(f"UPDATE documents SET status=?{', ' + cols if cols else ''} WHERE id=?",
                      (status, *fields.values(), doc_id))

    def replace_chunks(self, doc_id: str, rows: list[tuple[int, int | None, str, str, np.ndarray]]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            c.executemany(
                "INSERT INTO chunks VALUES (?,?,?,?,?,?,?)",
                [(f"{doc_id}#{i}", doc_id, i, page, section, text, vec.astype(np.float32).tobytes())
                 for i, page, section, text, vec in rows],
            )

    def delete_document(self, doc_id: str) -> None:
        doc = self.document(doc_id)
        if not doc:
            return
        with self.tx() as c:
            c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        self._gc_files([doc["sha256"]])

    def _gc_files(self, shas: list[str]) -> None:
        for sha in shas:
            if not self.q("SELECT 1 FROM documents WHERE sha256=? LIMIT 1", sha):
                (self.files / sha).unlink(missing_ok=True)

    # ---- chunks --------------------------------------------------------------------------------------------
    def chunks_for(self, cid: str) -> tuple[list[ChunkRow], np.ndarray]:
        rows = self.q(
            "SELECT k.id, k.doc_id, d.title, k.idx, k.page, k.section, k.text, k.embedding FROM chunks k "
            "JOIN documents d ON d.id=k.doc_id WHERE d.collection_id=? AND d.status='ready' ORDER BY d.created, k.idx",
            cid,
        )
        chunks = [ChunkRow(r["id"], r["doc_id"], r["title"], r["idx"], r["page"], r["section"], r["text"]) for r in rows]
        vecs = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 384), np.float32)
        return chunks, vecs

    def doc_chunks(self, doc_id: str) -> list[dict]:
        return [dict(r) for r in self.q("SELECT id, idx, page, section, text FROM chunks WHERE doc_id=? ORDER BY idx", doc_id)]

    # ---- questions -----------------------------------------------------------------------------------------
    def save_question(self, cid: str, question: str, answer: dict) -> str:
        qid = new_id("q")
        with self.tx() as c:
            c.execute("INSERT INTO questions VALUES (?,?,?,?,?)", (qid, cid, question, json.dumps(answer), time.time()))
        return qid

    def history(self, cid: str, limit: int = 30) -> list[dict]:
        rows = self.q("SELECT id, question, answer, created FROM questions WHERE collection_id=? ORDER BY created DESC LIMIT ?",
                      cid, limit)
        return [{**dict(r), "answer": json.loads(r["answer"])} for r in reversed(rows)]

    def clear_history(self, cid: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM questions WHERE collection_id=?", (cid,))

    # ---- flashcards ----------------------------------------------------------------------------------------
    def add_cards(self, cid: str, doc_id: str, cards: list[dict]) -> int:
        now = time.time()
        with self.tx() as c:
            c.executemany(
                "INSERT INTO cards (id, collection_id, doc_id, chunk_id, front, back, box, due, created) VALUES (?,?,?,?,?,?,1,?,?)",
                [(new_id("card"), cid, doc_id, k["chunk_id"], k["front"], k["back"], now, now) for k in cards],
            )
        return len(cards)

    def due_cards(self, cid: str, limit: int = 20) -> list[dict]:
        rows = self.q(
            "SELECT k.*, d.title AS doc_title FROM cards k JOIN documents d ON d.id=k.doc_id "
            "WHERE k.collection_id=? AND k.due<=? ORDER BY k.box, k.due LIMIT ?",
            cid, time.time(), limit,
        )
        return [dict(r) for r in rows]

    def card_stats(self, cid: str) -> dict:
        now = time.time()
        r = self.q(
            "SELECT COUNT(*) AS total, SUM(due<=?) AS due, SUM(box>=4) AS learned FROM cards WHERE collection_id=?", now, cid
        )[0]
        nxt = self.q("SELECT MIN(due) AS d FROM cards WHERE collection_id=? AND due>?", cid, now)[0]["d"]
        return {"total": r["total"] or 0, "due": r["due"] or 0, "learned": r["learned"] or 0, "next_due": nxt}

    def review(self, card_id: str, grade: str) -> dict | None:
        """grade: again | good | easy. Leitner: again -> box 1 now; good -> +1 box; easy -> +2 boxes."""
        r = self.q("SELECT * FROM cards WHERE id=?", card_id)
        if not r:
            return None
        card = dict(r[0])
        box = card["box"]
        if grade == "again":
            box, lapses = 1, card["lapses"] + 1
        else:
            box, lapses = min(len(INTERVALS_DAYS), box + (2 if grade == "easy" else 1)), card["lapses"]
        due = time.time() + INTERVALS_DAYS[box - 1] * DAY + (60 if grade == "again" else 0)
        with self.tx() as c:
            c.execute("UPDATE cards SET box=?, due=?, reviews=reviews+1, lapses=? WHERE id=?", (box, due, lapses, card_id))
        return {"id": card_id, "box": box, "due": due}

    def delete_card(self, card_id: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM cards WHERE id=?", (card_id,))
