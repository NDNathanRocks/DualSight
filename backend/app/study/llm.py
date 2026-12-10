"""A free-tier-friendly chain of OpenAI-compatible chat providers.

Order: Groq large model -> Groq small model (a separate rate-limit bucket) -> an optional fallback (Google AI Studio's
OpenAI-compatible endpoint, or a local llama.cpp / Ollama server). A provider that answers 429 is skipped until its
retry-after passes, so a capped provider costs one fast failure instead of a long wait. If every provider fails the
caller falls back to an extractive answer (the best passages, quoted), so the study app never just errors out.

API keys live only in the Authorization header built here; they never appear in logs, events or errors.
"""
import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx

from app.config import Settings

log = logging.getLogger("dualsight.study")
GROQ_BASE = "https://api.groq.com/openai/v1"


@dataclass
class Provider:
    label: str
    base_url: str
    model: str
    api_key: str | None
    blocked_until: float = 0.0
    json_mode: bool = True


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tried: list[str] = field(default_factory=list)


class AllProvidersFailed(Exception):
    def __init__(self, tried: list[str]):
        super().__init__("no LLM provider available")
        self.tried = tried


class ProviderChain:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.providers: list[Provider] = []
        if settings.groq_api_key:
            self.providers.append(Provider("groq", GROQ_BASE, settings.groq_heavy_model, settings.groq_api_key))
            if settings.groq_fast_model != settings.groq_heavy_model:
                self.providers.append(Provider("groq-fast", GROQ_BASE, settings.groq_fast_model, settings.groq_api_key))
        if settings.study_fallback_base_url and settings.study_fallback_model:
            self.providers.append(Provider("fallback", settings.study_fallback_base_url.rstrip("/"),
                                           settings.study_fallback_model, settings.study_fallback_api_key))
        self._transport = transport

    @property
    def available(self) -> bool:
        return bool(self.providers)

    def status(self) -> list[dict]:
        now = time.time()
        return [{"label": p.label, "model": p.model, "cooling_s": max(0, round(p.blocked_until - now))} for p in self.providers]

    async def complete_json(self, messages: list[dict], max_tokens: int = 1200) -> Completion:
        tried: list[str] = []
        for p in self.providers:
            if time.time() < p.blocked_until:
                tried.append(f"{p.label}: cooling down")
                continue
            body: dict = {"model": p.model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
            if p.json_mode:
                body["response_format"] = {"type": "json_object"}
            if p.model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = "low"
                body["max_tokens"] = max_tokens + 600  # hidden reasoning tokens come out of the same budget
            headers = {"Authorization": f"Bearer {p.api_key}"} if p.api_key else {}
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=8.0), transport=self._transport) as c:
                    r = await c.post(f"{p.base_url}/chat/completions", json=body, headers=headers)
            except httpx.HTTPError as e:
                tried.append(f"{p.label}: {type(e).__name__}")
                p.blocked_until = time.time() + 20
                continue
            if r.status_code == 429:
                try:
                    wait = float(r.headers.get("retry-after", "30"))
                except ValueError:
                    wait = 30.0
                p.blocked_until = time.time() + min(max(wait, 5.0), 3600.0)
                tried.append(f"{p.label}: rate limited")
                continue
            if r.status_code == 400 and p.json_mode and "response_format" in r.text:
                p.json_mode = False  # some servers reject JSON mode; the prompt still asks for JSON
                return await self.complete_json(messages, max_tokens)
            if r.status_code >= 400:
                tried.append(f"{p.label}: HTTP {r.status_code}")
                if r.status_code >= 500:
                    p.blocked_until = time.time() + 20
                continue
            try:
                data = r.json()
                text = data["choices"][0]["message"]["content"] or ""
            except (ValueError, KeyError, IndexError, TypeError):
                tried.append(f"{p.label}: malformed response")
                continue
            u = data.get("usage") or {}
            return Completion(text, p.label, p.model, int(u.get("prompt_tokens", 0) or 0),
                              int(u.get("completion_tokens", 0) or 0), tried)
        raise AllProvidersFailed(tried)


def parse_json(text: str) -> dict:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end <= start:
        raise json.JSONDecodeError("no JSON object", t, 0)
    obj = json.loads(t[start : end + 1])
    if not isinstance(obj, dict):
        raise json.JSONDecodeError("not an object", t, 0)
    return obj
