from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class ObservationHandle:
    """Safe wrapper around an active Langfuse observation (or no-op when disabled)."""

    _obs: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def update(
        self,
        *,
        output: Any = None,
        model: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        level: str | None = None,
        status_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if self._obs is None:
            return
        kwargs: dict[str, Any] = {}
        if output is not None:
            kwargs["output"] = output
        if model is not None:
            kwargs["model"] = model
        if prompt_tokens is not None or completion_tokens is not None:
            p = int(prompt_tokens or 0)
            c = int(completion_tokens or 0)
            kwargs["usage_details"] = {"input": p, "output": c, "total": p + c}
        if level is not None:
            kwargs["level"] = level
        if status_message is not None:
            kwargs["status_message"] = status_message
        if metadata:
            merged = {**self.metadata, **metadata}
            kwargs["metadata"] = merged
        if not kwargs:
            return
        try:
            self._obs.update(**kwargs)
        except Exception as exc:  # pragma: no cover - observability must never break app flow
            logger.debug("Langfuse observation update skipped: %s", exc)


class ObservabilityManager:
    """Optional Langfuse (OpenTelemetry) observability wrapper.

    When LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are unset, every method is a zero-cost no-op.
    """

    def __init__(self, settings: Settings | None = None, client: Any = None) -> None:
        self._settings = settings or get_settings()
        self._client: Any = client
        self._initialized: bool = client is not None

    @property
    def enabled(self) -> bool:
        return self._client is not None or self._settings.langfuse_active

    def _get_client(self) -> Any:
        if self._initialized:
            return self._client
        self._initialized = True
        # Never send real network traces during automated pytest runs
        if os.environ.get("PYTEST_CURRENT_TEST") or not self._settings.langfuse_active:
            return None
        try:
            from langfuse import Langfuse

            endpoint = self._settings.langfuse_endpoint
            self._client = Langfuse(
                public_key=self._settings.langfuse_public_key.strip(),
                secret_key=self._settings.langfuse_secret_key.strip(),
                base_url=endpoint,
                environment=self._settings.app_env,
                release="1.6.0",
            )
            logger.info("Langfuse observability initialized (base_url=%s)", endpoint)
        except Exception as exc:
            logger.warning("Langfuse initialization failed; continuing without tracing: %s", exc)
            self._client = None
        return self._client

    @contextmanager
    def observe(
        self,
        *,
        name: str,
        as_type: str = "span",
        input: Any = None,
        model: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[ObservationHandle]:
        client = self._get_client()
        if client is None:
            yield ObservationHandle()
            return

        kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
        if input is not None:
            kwargs["input"] = input
        if model is not None:
            kwargs["model"] = model
        if metadata is not None:
            kwargs["metadata"] = metadata

        try:
            cm = client.start_as_current_observation(**kwargs)
        except Exception as exc:  # pragma: no cover
            logger.debug("Langfuse start_as_current_observation failed: %s", exc)
            yield ObservationHandle()
            return

        with cm as obs:
            yield ObservationHandle(_obs=obs, metadata=dict(metadata or {}))

    @contextmanager
    def trace_analysis(
        self,
        *,
        ticker: str,
        language: str,
        strategy_id: str,
    ) -> Iterator[ObservationHandle]:
        with self.observe(
            name=f"investgenius.analysis:{ticker.upper()}",
            as_type="agent",
            input={"ticker": ticker.upper(), "language": language, "strategy_id": strategy_id},
            metadata={"ticker": ticker.upper(), "language": language, "strategy_id": strategy_id},
        ) as handle:
            yield handle

    @contextmanager
    def trace_generation(
        self,
        *,
        name: str,
        model: str,
        input: Any,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[ObservationHandle]:
        with self.observe(
            name=name,
            as_type="generation",
            model=model,
            input=input,
            metadata=metadata,
        ) as handle:
            yield handle

    def score_current_trace(
        self,
        *,
        name: str,
        value: float,
        comment: str | None = None,
    ) -> None:
        client = self._get_client()
        if client is None:
            return
        try:
            kwargs: dict[str, Any] = {"name": name, "value": value}
            if comment:
                kwargs["comment"] = comment
            client.score_current_trace(**kwargs)
        except Exception as exc:  # pragma: no cover
            logger.debug("Langfuse score_current_trace skipped: %s", exc)

    def flush(self) -> None:
        if self._client is None:
            return
        try:
            self._client.flush()
        except Exception as exc:  # pragma: no cover
            logger.debug("Langfuse flush skipped: %s", exc)

    def shutdown(self) -> None:
        if self._client is None:
            return
        try:
            self._client.shutdown()
        except Exception as exc:  # pragma: no cover
            logger.debug("Langfuse shutdown skipped: %s", exc)


_observability: ObservabilityManager | None = None


def get_observability() -> ObservabilityManager:
    global _observability
    if _observability is None:
        _observability = ObservabilityManager()
    return _observability


def reset_observability(manager: ObservabilityManager | None = None) -> None:
    """Replace or clear the global observability singleton (used in tests)."""
    global _observability
    _observability = manager
