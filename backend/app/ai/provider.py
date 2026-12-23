"""Pluggable LLM providers (fake, Cerebras, Groq, Gemini) with fallback & quota cooldown."""

import json
import logging
import re
import time
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)")
DEFAULT_QUOTA_RESERVE = 2


def parse_reset_seconds(value: str | None, *, default: float = 60.0) -> float:
    """Parse Retry-After or x-ratelimit-reset-* header values (e.g. '12s', '1m30s', '45')."""
    if not value:
        return default
    text = value.strip().lower()
    try:
        secs = float(text)
        return max(1.0, min(secs, 86400.0))
    except ValueError:
        pass
    matches = _DURATION_PART_RE.findall(text)
    if not matches:
        return default
    total = 0.0
    for num_str, unit in matches:
        num = float(num_str)
        if unit == "ms":
            total += num / 1000.0
        elif unit == "s":
            total += num
        elif unit == "m":
            total += num * 60.0
        elif unit == "h":
            total += num * 3600.0
        elif unit == "d":
            total += num * 86400.0
    return max(1.0, min(total, 86400.0))


def extract_rate_limit_hint(headers: httpx.Headers) -> tuple[int | None, float | None]:
    """Return (min_remaining_requests, reset_seconds) from standard rate-limit headers."""
    remaining_candidates: list[int] = []
    for key in (
        "x-ratelimit-remaining-requests",
        "x-ratelimit-remaining-requests-minute",
        "x-ratelimit-remaining-requests-day",
    ):
        raw = headers.get(key)
        if raw is not None:
            try:
                remaining_candidates.append(int(raw))
            except ValueError:
                continue
    remaining = min(remaining_candidates) if remaining_candidates else None

    reset_raw = (
        headers.get("retry-after")
        or headers.get("x-ratelimit-reset-requests")
        or headers.get("x-ratelimit-reset-requests-minute")
    )
    reset_secs = parse_reset_seconds(reset_raw) if reset_raw is not None else None
    return remaining, reset_secs


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse a JSON object from an LLM response, stripping optional markdown fences."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = _JSON_BLOCK_RE.search(text)
        if not match:
            raise
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("LLM response did not contain a JSON object")
    return parsed


class LLMProvider(Protocol):
    name: str

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]: ...

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str: ...


class FakeLLMProvider:
    """Deterministic local provider used in tests and when LLM_PROVIDER=fake."""

    name = "fake"

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        _ = (system_prompt, timeout_seconds)
        lowered = user_prompt.lower()
        if "moderation" in system_prompt.lower():
            return {"allowed": True, "reason": "ok"}
        if "intent" in system_prompt.lower():
            if "top scorer" in lowered or "highest scorer" in lowered:
                return {"intent": "top_scorer", "params": {}}
            if "wicket" in lowered:
                return {"intent": "top_wicket_taker", "params": {}}
            if "run rate" in lowered:
                return {"intent": "run_rate", "params": {}}
            if "score" in lowered:
                return {"intent": "score", "params": {}}
            return {"intent": "unsupported", "params": {}}
        return {"ok": True}

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        _ = (system_prompt, user_prompt, timeout_seconds)
        raise RuntimeError("FakeLLMProvider triggers template fallback")


class _OpenAICompatibleProvider:
    """Shared client for OpenAI-compatible chat completions APIs (Groq, Cerebras)."""

    def __init__(self, *, name: str, url: str, api_key: str, model: str) -> None:
        self.name = name
        self._url = url
        self._api_key = api_key
        self._model = model
        self.last_remaining: int | None = None
        self.last_reset_seconds: float | None = None

    async def _call(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
        json_mode: bool,
    ) -> str:
        if not self._api_key:
            raise RuntimeError(f"{self.name.upper()}_API_KEY is not configured")
        body: dict[str, Any] = {
            "model": self._model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(self._url, json=body, headers=headers)
            remaining, reset_secs = extract_rate_limit_hint(resp.headers)
            self.last_remaining = remaining
            self.last_reset_seconds = reset_secs
            resp.raise_for_status()
            data = resp.json()
        return str(data["choices"][0]["message"]["content"]).strip()

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        raw = await self._call(
            system_prompt,
            user_prompt,
            timeout_seconds=timeout_seconds,
            json_mode=True,
        )
        return extract_json_object(raw)

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        return await self._call(
            system_prompt,
            user_prompt,
            timeout_seconds=timeout_seconds,
            json_mode=False,
        )


class GroqProvider(_OpenAICompatibleProvider):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(
            name="groq",
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key=api_key,
            model=model,
        )


class CerebrasProvider(_OpenAICompatibleProvider):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(
            name="cerebras",
            url="https://api.cerebras.ai/v1/chat/completions",
            api_key=api_key,
            model=model,
        )


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    async def _call(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
        json_mode: bool,
    ) -> str:
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )
        gen_config: dict[str, Any] = {"temperature": 0.2}
        if json_mode:
            gen_config["responseMimeType"] = "application/json"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        headers = {"x-goog-api-key": self._api_key}
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(url, json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        return str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        raw = await self._call(
            system_prompt,
            user_prompt,
            timeout_seconds=timeout_seconds,
            json_mode=True,
        )
        return extract_json_object(raw)

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        return await self._call(
            system_prompt,
            user_prompt,
            timeout_seconds=timeout_seconds,
            json_mode=False,
        )


def _cooldown_seconds_for_error(exc: Exception) -> float:
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        return 60.0
    return 15.0


class FallbackLLMProvider:
    """Tries providers in order; switches proactively when remaining quota <= reserve."""

    def __init__(
        self,
        providers: list[LLMProvider],
        *,
        quota_reserve: int = DEFAULT_QUOTA_RESERVE,
    ) -> None:
        if not providers:
            raise ValueError("FallbackLLMProvider requires at least one provider")
        self._providers = providers
        self._quota_reserve = quota_reserve
        self._cooldown_until: dict[str, float] = {}
        self.name = ",".join(p.name for p in providers)

    def _active_providers(self) -> list[LLMProvider]:
        now = time.monotonic()
        return [p for p in self._providers if self._cooldown_until.get(p.name, 0.0) <= now]

    def _update_quota_from_provider(self, provider: LLMProvider) -> None:
        remaining = getattr(provider, "last_remaining", None)
        reset_secs = getattr(provider, "last_reset_seconds", None)
        if isinstance(remaining, int) and remaining <= self._quota_reserve:
            wait = float(reset_secs) if isinstance(reset_secs, int | float) else 60.0
            self._cooldown_until[provider.name] = time.monotonic() + max(1.0, wait)
            logger.info(
                "LLM provider=%s near quota (%d remaining <= %d reserve); "
                "proactively switching for %.0fs",
                provider.name,
                remaining,
                self._quota_reserve,
                wait,
            )

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        last_err: Exception | None = None
        for provider in self._active_providers():
            try:
                result = await provider.complete_json(
                    system_prompt,
                    user_prompt,
                    timeout_seconds=timeout_seconds,
                )
                self._update_quota_from_provider(provider)
                return result
            except Exception as exc:
                last_err = exc
                cd = _cooldown_seconds_for_error(exc)
                self._cooldown_until[provider.name] = time.monotonic() + cd
                logger.warning(
                    "LLM provider=%s failed (%s); switching immediately (skip %.0fs)",
                    provider.name,
                    type(exc).__name__,
                    cd,
                )
        raise RuntimeError(f"All LLM providers failed or are cooling down: {last_err}")

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        last_err: Exception | None = None
        for provider in self._active_providers():
            try:
                result = await provider.complete_text(
                    system_prompt,
                    user_prompt,
                    timeout_seconds=timeout_seconds,
                )
                self._update_quota_from_provider(provider)
                return result
            except Exception as exc:
                last_err = exc
                cd = _cooldown_seconds_for_error(exc)
                self._cooldown_until[provider.name] = time.monotonic() + cd
                logger.warning(
                    "LLM provider=%s failed (%s); switching immediately (skip %.0fs)",
                    provider.name,
                    type(exc).__name__,
                    cd,
                )
        raise RuntimeError(f"All LLM providers failed or are cooling down: {last_err}")


_cached_provider: LLMProvider | None = None
_cached_provider_key: str | None = None


def _build_single_provider(name: str) -> LLMProvider | None:
    settings = get_settings()
    if name == "cerebras":
        if not settings.cerebras_api_key:
            logger.warning("Skipping cerebras provider: CEREBRAS_API_KEY is empty")
            return None
        return CerebrasProvider(api_key=settings.cerebras_api_key, model=settings.cerebras_model)
    if name == "groq":
        if not settings.groq_api_key:
            logger.warning("Skipping groq provider: GROQ_API_KEY is empty")
            return None
        return GroqProvider(api_key=settings.groq_api_key, model=settings.groq_model)
    if name == "gemini":
        if not settings.gemini_api_key:
            logger.warning("Skipping gemini provider: GEMINI_API_KEY is empty")
            return None
        return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)
    if name == "fake":
        return FakeLLMProvider()
    logger.warning("Unknown LLM provider '%s'; ignoring", name)
    return None


def get_llm_provider() -> LLMProvider:
    """Build (and cache) the configured provider or FallbackLLMProvider chain."""
    global _cached_provider, _cached_provider_key
    settings = get_settings()
    cache_key = (
        f"{settings.llm_provider}|{bool(settings.cerebras_api_key)}|"
        f"{bool(settings.groq_api_key)}|{bool(settings.gemini_api_key)}"
    )
    if _cached_provider is not None and _cached_provider_key == cache_key:
        return _cached_provider

    names = [n.strip().lower() for n in settings.llm_provider.split(",") if n.strip()]
    providers: list[LLMProvider] = []
    for name in names:
        built = _build_single_provider(name)
        if built is not None:
            providers.append(built)

    if not providers:
        result: LLMProvider = FakeLLMProvider()
    elif len(providers) == 1:
        result = providers[0]
    else:
        result = FallbackLLMProvider(providers)

    _cached_provider = result
    _cached_provider_key = cache_key
    return result
