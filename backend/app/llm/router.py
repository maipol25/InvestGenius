from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Generic, TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.observability import get_observability

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Signature for pluggable completion callable (used for dependency injection in tests)
CompletionFn = Callable[[str, list[dict[str, str]], float], Awaitable[tuple[str, int, int]]]


class LLMRouterError(RuntimeError):
    """Raised when all models in the fallback chain fail to produce a valid response."""


@dataclass
class LLMUsage:
    model_used: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1


@dataclass
class LLMResult(Generic[T]):
    data: T
    usage: LLMUsage
    raw_text: str = ""


def _extract_json_payload(raw_text: str) -> str:
    """Extract a JSON object/array from raw LLM text (handles markdown code fences and chatter)."""
    text = raw_text.strip()
    if not text:
        return text

    # Strip ```json ... ``` or ``` ... ``` fences
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    # Fast path if already clean JSON
    if (text.startswith("{") and text.endswith("}")) or (
        text.startswith("[") and text.endswith("]")
    ):
        return text

    # Fallback: locate the outermost JSON object
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1]

    return text


class LLMRouter:
    """Resilient OpenRouter LLM router with concurrency semaphore, exponential backoff,
    model fallback chain, Pydantic structured-output repair, and per-call telemetry.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        client: AsyncOpenAI | None = None,
        completion_fn: CompletionFn | None = None,
        max_retries_per_model: int = 3,
        base_backoff_seconds: float = 1.0,
        enable_openrouter_free_fallback: bool = True,
    ) -> None:
        self.settings = settings or get_settings()
        self.max_retries_per_model = max_retries_per_model
        self.base_backoff_seconds = base_backoff_seconds
        self.enable_openrouter_free_fallback = enable_openrouter_free_fallback
        self._semaphore = asyncio.Semaphore(max(1, self.settings.llm_max_concurrency))
        self._completion_fn = completion_fn

        if client is not None:
            self._client: AsyncOpenAI | None = client
        elif completion_fn is None:
            self._client = AsyncOpenAI(
                api_key=self.settings.openrouter_api_key or "missing-key",
                base_url=self.settings.openrouter_base_url,
                timeout=float(self.settings.llm_timeout_seconds),
                max_retries=0,  # Managed explicitly by our backoff + fallback loop
                default_headers={
                    "HTTP-Referer": "https://investgenius.local",
                    "X-Title": "InvestGenius Research Terminal",
                },
            )
        else:
            self._client = None

    @property
    def model_chain(self) -> list[str]:
        chain: list[str] = []
        candidates = [self.settings.llm_primary_model, *self.settings.fallback_model_list]
        if (
            self.enable_openrouter_free_fallback
            and "openrouter.ai" in self.settings.openrouter_base_url
            and any(m.endswith(":free") for m in candidates if m)
        ):
            candidates.append("openrouter/free")
        for model in candidates:
            m = model.strip()
            if m and m not in chain:
                chain.append(m)
        return chain

    async def _raw_complete(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> tuple[str, int, int]:
        if self._completion_fn is not None:
            return await self._completion_fn(model, messages, temperature)

        if not self.settings.openrouter_api_key:
            raise LLMRouterError(
                "OPENROUTER_API_KEY is not configured. Please set it in your local .env file."
            )

        assert self._client is not None
        extra_body: dict[str, Any] | None = (
            {"reasoning": {"enabled": False}}
            if "openrouter.ai" in self.settings.openrouter_base_url
            else None
        )
        response = await asyncio.wait_for(
            self._client.chat.completions.create(
                model=model,
                messages=messages,  # type: ignore[arg-type]
                temperature=temperature,
                extra_body=extra_body,
            ),
            timeout=float(self.settings.llm_timeout_seconds),
        )
        content = response.choices[0].message.content or "" if response.choices else ""
        prompt_tokens = int(getattr(response.usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(response.usage, "completion_tokens", 0) or 0)
        return content, prompt_tokens, completion_tokens

    def _is_retryable_error(self, exc: Exception) -> bool:
        if isinstance(exc, (RateLimitError, APITimeoutError, APIConnectionError, TimeoutError)):
            return True
        if isinstance(exc, APIStatusError):
            # 429 rate limit, 408 timeout, 5xx upstream errors are retryable
            return exc.status_code in (408, 429) or exc.status_code >= 500
        return False

    async def _call_model_with_backoff(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> tuple[str, int, int, int]:
        """Call a single model with concurrency semaphore and exponential backoff + jitter."""
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries_per_model + 1):
            try:
                async with self._semaphore:
                    content, p_tok, c_tok = await self._raw_complete(model, messages, temperature)
                return content, p_tok, c_tok, attempt
            except Exception as exc:
                last_exc = exc
                if not self._is_retryable_error(exc):
                    logger.warning(
                        "Non-retryable error on model %s (%s): %s",
                        model,
                        type(exc).__name__,
                        exc,
                    )
                    raise
                if attempt >= self.max_retries_per_model:
                    logger.warning(
                        "Model %s exhausted %d retries (%s): %s",
                        model,
                        self.max_retries_per_model,
                        type(exc).__name__,
                        exc,
                    )
                    raise
                delay = self.base_backoff_seconds * (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
                logger.info(
                    "Retryable error on %s (attempt %d/%d): %s. Backing off %.2fs...",
                    model,
                    attempt,
                    self.max_retries_per_model,
                    type(exc).__name__,
                    delay,
                )
                await asyncio.sleep(delay)

        assert last_exc is not None
        raise last_exc

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.2,
    ) -> LLMResult[T]:
        """Call OpenRouter with fallback chain and enforce Pydantic JSON output with 1-shot repair."""
        schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        enforced_system = (
            f"{system_prompt}\n\n"
            "CRITICAL OUTPUT FORMAT:\n"
            "Respond ONLY with a single valid JSON object matching this exact JSON Schema. "
            "Do NOT wrap in markdown explanations or add trailing text.\n"
            f"JSON_SCHEMA: {schema_json}"
        )
        base_messages = [
            {"role": "system", "content": enforced_system},
            {"role": "user", "content": user_prompt},
        ]

        start_ts = time.perf_counter()
        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_attempts = 0
        errors: list[str] = []

        obs = get_observability()
        with obs.trace_generation(
            name=f"llm.structured:{response_model.__name__}",
            model=self.settings.llm_primary_model,
            input={"system_chars": len(system_prompt), "user_prompt": user_prompt[:1200]},
            metadata={"response_model": response_model.__name__, "temperature": temperature},
        ) as gen:
            for model in self.model_chain:
                try:
                    raw_text, p_tok, c_tok, attempts = await self._call_model_with_backoff(
                        model=model,
                        messages=base_messages,
                        temperature=temperature,
                    )
                    total_prompt_tokens += p_tok
                    total_completion_tokens += c_tok
                    total_attempts += attempts
                except Exception as exc:
                    errors.append(f"{model}: {type(exc).__name__}: {exc}")
                    continue

                if not raw_text.strip():
                    errors.append(f"{model}: empty response content")
                    continue

                # Parse & validate; on ValidationError/JSONDecodeError, auto-repair once
                parsed, validation_error = self._try_parse(raw_text, response_model)
                if parsed is not None:
                    latency_ms = int((time.perf_counter() - start_ts) * 1000)
                    gen.update(
                        output=raw_text[:2000],
                        model=model,
                        prompt_tokens=total_prompt_tokens,
                        completion_tokens=total_completion_tokens,
                        metadata={"attempts": total_attempts, "latency_ms": latency_ms, "repaired": False},
                    )
                    return LLMResult(
                        data=parsed,
                        usage=LLMUsage(
                            model_used=model,
                            prompt_tokens=total_prompt_tokens,
                            completion_tokens=total_completion_tokens,
                            latency_ms=latency_ms,
                            attempts=total_attempts,
                        ),
                        raw_text=raw_text,
                    )

                logger.info(
                    "Structured output validation failed on %s; attempting 1-shot repair. Error: %s",
                    model,
                    validation_error,
                )
                repair_messages = [
                    *base_messages,
                    {"role": "assistant", "content": raw_text},
                    {
                        "role": "user",
                        "content": (
                            "Your previous JSON output failed schema validation with this exact error:\n"
                            f"{validation_error}\n\n"
                            "Return ONLY a corrected, valid JSON object matching the JSON_SCHEMA."
                        ),
                    },
                ]
                try:
                    repaired_text, p_tok2, c_tok2, attempts2 = await self._call_model_with_backoff(
                        model=model,
                        messages=repair_messages,
                        temperature=0.0,
                    )
                    total_prompt_tokens += p_tok2
                    total_completion_tokens += c_tok2
                    total_attempts += attempts2
                except Exception as exc:
                    errors.append(f"{model} (repair): {type(exc).__name__}: {exc}")
                    continue

                parsed2, validation_error2 = self._try_parse(repaired_text, response_model)
                if parsed2 is not None:
                    latency_ms = int((time.perf_counter() - start_ts) * 1000)
                    gen.update(
                        output=repaired_text[:2000],
                        model=model,
                        prompt_tokens=total_prompt_tokens,
                        completion_tokens=total_completion_tokens,
                        metadata={"attempts": total_attempts, "latency_ms": latency_ms, "repaired": True},
                    )
                    return LLMResult(
                        data=parsed2,
                        usage=LLMUsage(
                            model_used=model,
                            prompt_tokens=total_prompt_tokens,
                            completion_tokens=total_completion_tokens,
                            latency_ms=latency_ms,
                            attempts=total_attempts,
                        ),
                        raw_text=repaired_text,
                    )

                errors.append(f"{model} (schema mismatch after repair): {validation_error2}")

            err_msg = "All OpenRouter models in the fallback chain failed:\n- " + "\n- ".join(errors)
            gen.update(level="ERROR", status_message=err_msg[:500])
            raise LLMRouterError(err_msg)

    async def generate_chat(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.35,
    ) -> tuple[str, LLMUsage]:
        """Multi-turn chat completion (supports multimodal image_url blocks) with resilient fallback."""
        full_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}, *messages]
        start_ts = time.perf_counter()
        total_p = 0
        total_c = 0
        total_attempts = 0
        errors: list[str] = []

        def _strip_images(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
            plain: list[dict[str, Any]] = []
            for m in msgs:
                c = m.get("content")
                if isinstance(c, list):
                    texts = [
                        str(p.get("text") or "")
                        for p in c
                        if isinstance(p, dict) and p.get("type") == "text"
                    ]
                    img_cnt = sum(1 for p in c if isinstance(p, dict) and p.get("type") == "image_url")
                    note = f"\n[{img_cnt} image(s) attached — current fallback model is text-only]" if img_cnt else ""
                    plain.append({"role": m.get("role", "user"), "content": ("\n".join(texts) + note).strip()})
                else:
                    plain.append(m)
            return plain

        has_images = any(
            isinstance(m.get("content"), list)
            and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
            for m in full_messages
        )

        obs = get_observability()
        with obs.trace_generation(
            name="llm.chat",
            model=self.settings.llm_primary_model,
            input={"message_count": len(messages), "has_images": has_images},
            metadata={"temperature": temperature, "has_images": has_images},
        ) as gen:
            for idx, model in enumerate(self.model_chain):
                use_msgs = full_messages if (not has_images or "vl" in model.lower() or "omni" in model.lower() or "gemma-4" in model.lower() or idx == 0) else _strip_images(full_messages)
                try:
                    raw_text, p_tok, c_tok, attempts = await self._call_model_with_backoff(
                        model=model,
                        messages=use_msgs,
                        temperature=temperature,
                    )
                    total_p += p_tok
                    total_c += c_tok
                    total_attempts += attempts
                    if raw_text.strip():
                        latency_ms = int((time.perf_counter() - start_ts) * 1000)
                        gen.update(
                            output=raw_text.strip()[:2000],
                            model=model,
                            prompt_tokens=total_p,
                            completion_tokens=total_c,
                            metadata={"attempts": total_attempts, "latency_ms": latency_ms},
                        )
                        return raw_text.strip(), LLMUsage(
                            model_used=model,
                            prompt_tokens=total_p,
                            completion_tokens=total_c,
                            latency_ms=latency_ms,
                            attempts=total_attempts,
                        )
                    errors.append(f"{model}: empty response content")
                except Exception as exc:
                    errors.append(f"{model}: {type(exc).__name__}: {exc}")

            err_msg = "All OpenRouter models failed for chat:\n- " + "\n- ".join(errors)
            gen.update(level="ERROR", status_message=err_msg[:500])
            raise LLMRouterError(err_msg)

    @staticmethod
    def _try_parse(raw_text: str, response_model: type[T]) -> tuple[T | None, str | None]:
        extracted = _extract_json_payload(raw_text)
        try:
            payload = json.loads(extracted)
            return response_model.model_validate(payload), None
        except (json.JSONDecodeError, ValidationError) as exc:
            return None, str(exc)


def get_llm_router(settings: Settings | None = None) -> LLMRouter:
    return LLMRouter(settings=settings or get_settings())
