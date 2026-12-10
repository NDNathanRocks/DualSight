from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    groq_api_key: str | None = None
    groq_heavy_model: str = "openai/gpt-oss-120b"  # the Llama 3.x ids return 404 model_not_found on current keys
    groq_fast_model: str = "openai/gpt-oss-20b"
    redis_url: str | None = None
    database_url: str | None = None  # enables pgvector
    cors_origins: str = "http://localhost:3000"
    cache_threshold: float = 0.92
    embedding_backend: str = "fastembed"  # "fastembed" | "hashing" (tests / offline)
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    force_demo: bool = False
    corpus_dir: Path = BACKEND_DIR / "data" / "corpus"
    cache_dir: Path = BACKEND_DIR / ".cache"
    rate_limit_per_min: int = 30
    rate_limit_meta_per_min: int = 120  # knowledge-base / cache-reset routes (they hit disk or mutate state)
    sim_time_scale: float = 1.0  # 0 = instant (tests); 1 = realistic pacing
    enterprise_usd_per_million: float = 15.0
    cost_ratio_8b: float = 1 / 15  # per-token price of the 8B tier relative to 70B (enterprise cost model)

    # --- Groq parity policy (docs/contract-v2.md section 5) ---
    # Total time a call may spend queueing / backing off before the race degrades. Free-tier keys allow 8k
    # tokens/min and a full race uses ~4.5k, so a race started right after another needs ~20-30 s of refill.
    groq_retry_budget_s: float = 45.0
    groq_backoff_base_s: float = 0.5  # 0.5 -> 1 -> 2 s, capped by the budget and floored by retry-after
    groq_max_retries: int = 3
    groq_concurrency: int = 2  # asyncio.Semaphore per race
    groq_stagger_ms: float = 150.0  # engineered side's first Groq call starts this long after the race
    groq_stagger_jitter_ms: float = 50.0
    race_ttl_s: float = 120.0
    race_registry_max: int = 512

    # --- DualSight Agent (app/agent) ---
    # Cross-encoder for clue coverage, e.g. "Xenova/ms-marco-MiniLM-L-6-v2" (~23M params, ONNX, CPU). Off by default:
    # it adds ~175 MB of RAM, too much for a 512 MB host next to the embedding model. docs/agent-eval.md has the
    # with/without numbers.
    agent_reranker: str = ""
    agent_max_rounds: int = 3
    agent_max_tool_calls: int = 12
    agent_evidence_cap: int = 6

    # --- Study library (app/study): a private, password-protected document Q&A for one person ---
    # Disabled unless STUDY_PASSWORD is set. Everything below is free: local parsing/OCR/embeddings, Groq's free tier
    # for answers, and (optionally) a private Hugging Face dataset repo as durable storage.
    study_password: str | None = None
    study_secret: str | None = None  # token-signing key; derived from the password when unset
    study_data_dir: Path = BACKEND_DIR / ".study"
    study_max_upload_mb: int = 25
    study_max_pages: int = 400
    study_parse_timeout_s: float = 180.0
    study_token_days: int = 30
    # Durable storage on hosts with an ephemeral disk (Hugging Face Spaces, Render): a PRIVATE HF dataset repo.
    study_hf_repo: str | None = None  # e.g. "yourname/study-library"
    study_hf_token: str | None = None  # a write token for that repo only (fine-grained)
    # Extra OpenAI-compatible fallback used when both Groq models are rate-limited, e.g. Google AI Studio's free tier:
    #   STUDY_FALLBACK_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
    #   STUDY_FALLBACK_MODEL=gemini-3.8-flash   STUDY_FALLBACK_API_KEY=...
    # or a local server (llama.cpp / Ollama) for fully private use: http://localhost:11434/v1
    study_fallback_base_url: str | None = None
    study_fallback_model: str | None = None
    study_fallback_api_key: str | None = None
    # Cross-encoder (ONNX, CPU, ~80 MB) that double-checks a refusal before the study library says "not in your
    # documents": it fixed most wrong refusals on 600 benchmark questions (docs/study-retrieval-eval.md). It runs only
    # on questions about to be refused. "off" disables it. Re-ranking every search (AGENT_RERANKER) stays off: it
    # didn't change which passages reach the answer model.
    study_reranker: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # --- Security ---
    trust_proxy: bool = False  # honour X-Forwarded-For only behind a proxy we control (TRUST_PROXY=1)
    trusted_proxy_hops: int = 1  # how many right-most XFF entries were appended by our own proxies
    rate_limit_live_per_min: int = 6  # live (Groq) races per client per minute; beyond it races run in demo mode

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
