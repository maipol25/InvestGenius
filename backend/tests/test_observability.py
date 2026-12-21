from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm.router import LLMRouter
from app.observability import ObservabilityManager, reset_observability


class _DummyOutput(BaseModel):
    verdict: str


class _FakeObservation:
    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def update(self, **kwargs: Any) -> None:
        self.record.setdefault("updates", []).append(kwargs)


class _FakeLangfuseClient:
    def __init__(self) -> None:
        self.observations: list[dict[str, Any]] = []
        self.scores: list[dict[str, Any]] = []
        self.flushed = False
        self.shut_down = False

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any) -> Iterator[_FakeObservation]:
        rec = dict(kwargs)
        self.observations.append(rec)
        yield _FakeObservation(rec)

    def score_current_trace(self, **kwargs: Any) -> None:
        self.scores.append(kwargs)

    def flush(self) -> None:
        self.flushed = True

    def shutdown(self) -> None:
        self.shut_down = True


def test_observability_disabled_is_noop() -> None:
    settings = Settings(langfuse_public_key="", langfuse_secret_key="")
    mgr = ObservabilityManager(settings=settings)
    assert mgr.enabled is False

    with mgr.trace_analysis(ticker="AAPL", language="en", strategy_id="steady_compounder") as h:
        h.update(output={"ok": True}, prompt_tokens=10, completion_tokens=5)
    mgr.score_current_trace(name="guardrail_passed", value=1.0)
    mgr.flush()
    mgr.shutdown()


@pytest.mark.asyncio
async def test_router_records_langfuse_generation_and_tokens() -> None:
    fake = _FakeLangfuseClient()
    mgr = ObservabilityManager(client=fake)
    reset_observability(mgr)

    async def _fake_complete(
        model: str, messages: list[dict[str, str]], temperature: float
    ) -> tuple[str, int, int]:
        return '{"verdict": "HOLD"}', 120, 45

    try:
        router = LLMRouter(
            settings=Settings(
                openrouter_api_key="test-key",
                llm_primary_model="test/model:free",
                llm_fallback_models="",
            ),
            completion_fn=_fake_complete,
            enable_openrouter_free_fallback=False,
        )
        res = await router.generate_structured(
            system_prompt="Return JSON.",
            user_prompt="Evaluate AAPL.",
            response_model=_DummyOutput,
        )
        assert res.data.verdict == "HOLD"
        assert len(fake.observations) == 1
        obs = fake.observations[0]
        assert obs["as_type"] == "generation"
        assert obs["name"] == "llm.structured:_DummyOutput"
        assert obs["updates"][-1]["usage_details"] == {"input": 120, "output": 45, "total": 165}

        mgr.score_current_trace(name="guardrail_passed", value=1.0, comment="retries=0")
        mgr.flush()
        mgr.shutdown()
        assert fake.scores[0]["name"] == "guardrail_passed"
        assert fake.flushed is True
        assert fake.shut_down is True
    finally:
        reset_observability(None)
