"""Durable storage for hosts whose disk is wiped on restart (Hugging Face Spaces, Render free): a PRIVATE Hugging Face
dataset repo. Free, versioned (every sync is a commit, so earlier states can be restored), and restored on startup.

    startup:  download library.db + files/ from the repo into STUDY_DATA_DIR (before the store opens)
    running:  every 20 s, if anything changed, commit a consistent DB snapshot plus new/removed files
"""
import logging
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger("dualsight.study")
INTERVAL_S = 20.0


class HubSync:
    def __init__(self, repo: str, token: str, data_dir: Path):
        from huggingface_hub import HfApi

        self.repo, self.dir = repo, Path(data_dir)
        self.api = HfApi(token=token)
        self.remote: set[str] = set()
        self.last_sync: float | None = None
        self.last_error: str | None = None
        self._synced_version = -1
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def restore(self) -> None:
        """Create the private repo if needed, then pull its contents. Raises if the repo is reachable but not private."""
        from huggingface_hub import snapshot_download

        self.api.create_repo(self.repo, repo_type="dataset", private=True, exist_ok=True)
        info = self.api.repo_info(self.repo, repo_type="dataset")
        if not getattr(info, "private", False):
            raise RuntimeError(f"Refusing to use {self.repo}: the dataset repo is public. Make it private first.")
        self.remote = set(self.api.list_repo_files(self.repo, repo_type="dataset"))
        if "library.db" in self.remote:
            snapshot_download(self.repo, repo_type="dataset", local_dir=self.dir, token=self.api.token,
                              allow_patterns=["library.db", "files/*"])
            log.info("study library restored from %s (%d files)", self.repo, len(self.remote))

    def start(self, store) -> None:
        self._synced_version = store.version
        self._thread = threading.Thread(target=self._loop, args=(store,), daemon=True, name="study-sync")
        self._thread.start()

    def stop(self, store=None) -> None:
        self._stop.set()
        if store is not None:
            self.sync(store)  # final flush on shutdown

    def _loop(self, store) -> None:
        while not self._stop.wait(INTERVAL_S):
            if store.version != self._synced_version:
                self.sync(store)

    def sync(self, store) -> None:
        from huggingface_hub import CommitOperationAdd, CommitOperationDelete

        version = store.version
        try:
            with tempfile.TemporaryDirectory() as tmp:
                snap = Path(tmp) / "library.db"
                store.snapshot(snap)
                local = {f"files/{p.name}": p for p in store.files.iterdir() if p.is_file() and not p.name.endswith(".part")}
                ops = [CommitOperationAdd("library.db", str(snap))]
                ops += [CommitOperationAdd(name, str(p)) for name, p in local.items() if name not in self.remote]
                ops += [CommitOperationDelete(name) for name in self.remote if name.startswith("files/") and name not in local]
                self.api.create_commit(self.repo, ops, commit_message=f"sync {time.strftime('%Y-%m-%d %H:%M:%S')}",
                                       repo_type="dataset")
            self.remote = {"library.db", *local}
            self._synced_version = version
            self.last_sync, self.last_error = time.time(), None
        except Exception as e:  # keep serving; report it in /api/study/me and retry next tick
            self.last_error = type(e).__name__
            log.warning("study sync failed: %s", type(e).__name__)

    def status(self) -> dict:
        return {"repo": self.repo, "last_sync": self.last_sync, "error": self.last_error}
