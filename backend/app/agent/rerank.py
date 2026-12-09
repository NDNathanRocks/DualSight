"""Optional cross-encoder reranker (ONNX via fastembed, CPU). Off by default: the hosted demo runs in a small RAM
budget, and the evaluation decides whether it earns its place (docs/agent-eval.md)."""
import math
import threading
from functools import lru_cache


class CrossEncoder:
    def __init__(self, model_name: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = model_name
        self._model = TextCrossEncoder(model_name=model_name)
        self._lock = threading.Lock()
        self._memo: dict[tuple[str, str], float] = {}

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        """Raw relevance logits, one per doc (higher is more relevant). Memoised per (query, doc)."""
        missing = [d for d in docs if (query, d) not in self._memo]
        if missing:
            with self._lock:
                scores = list(self._model.rerank(query, missing))
            for d, s in zip(missing, scores, strict=True):
                self._memo[(query, d)] = float(s)
            if len(self._memo) > 20_000:
                self._memo.clear()
        return [self._memo[(query, d)] for d in docs]

    def relevance(self, query: str, docs: list[str]) -> list[float]:
        """Logits squashed to [0, 1]."""
        return [1 / (1 + math.exp(-s)) for s in self.rerank(query, docs)]


@lru_cache(maxsize=2)
def get_reranker(model_name: str | None) -> CrossEncoder | None:
    if not model_name or model_name.lower() in ("none", "off", "0"):
        return None
    return CrossEncoder(model_name)
