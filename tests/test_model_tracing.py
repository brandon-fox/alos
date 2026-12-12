"""Model call tracing port and decorators (spec 042 T002: FR-4201, FR-4202, FR-4203, FR-4208)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from alos.adapters.outbound.tracing import (
    TracedChatModel,
    TracedInference,
    TraceDispatcher,
    job_context,
)
from alos.application.ports.outbound import ModelTracePort
from alos.domain.inference import JobResult, ModelCall, ModelCallKind
from alos.domain.models.chat import ChatReply


class _Sink:
    def __init__(self, fail: bool = False, gate: threading.Event | None = None) -> None:
        self.calls: list[ModelCall] = []
        self.fail, self.gate = fail, gate

    def record(self, call: ModelCall) -> str | None:
        if self.gate is not None:
            self.gate.wait(5)
        if self.fail:
            raise RuntimeError("sink down")
        self.calls.append(call)
        return "span-1"


class _Counter:
    def __init__(self) -> None:
        self.counts: dict[str, float] = {}

    def inc_counter(self, name: str, amount: float = 1.0, labels: Any = None) -> float:
        self.counts[name] = self.counts.get(name, 0.0) + amount
        return self.counts[name]


class _Host:
    def __init__(self, error: Exception | None = None, done_reason: str = "stop") -> None:
        self.error, self.done_reason = error, done_reason

    def generate(self, model: str, prompt: str, **kw: Any) -> JobResult:
        if self.error is not None:
            raise self.error
        return JobResult(
            text="answer", model=model, done_reason=self.done_reason, tokens_in=7, tokens_out=3
        )

    def embed(self, model: str, text: str, **kw: Any) -> JobResult:
        return JobResult(text="", model=model, tokens_in=2, embedding_dim=768)


class _Chat:
    def chat(self, messages: list[dict[str, str]], **kw: Any) -> ChatReply:
        return ChatReply(content='{"x": 1}', model="m")


_T0 = datetime(2026, 12, 12, tzinfo=UTC)
_OPEN: list[TraceDispatcher] = []


def _embed() -> ModelCall:
    return ModelCall(kind=ModelCallKind.EMBED, model="m", started_at=_T0, latency=timedelta(0))


@pytest.fixture(autouse=True)
def _close_dispatchers() -> Iterator[None]:
    yield
    while _OPEN:
        _OPEN.pop().close(timeout=1)


def _dispatcher(sink: _Sink, **kw: Any) -> TraceDispatcher:
    _OPEN.append(TraceDispatcher(sink, **kw))
    return _OPEN[-1]


def _traced(sink: _Sink, host: _Host | None = None, **kw: Any) -> tuple[TracedInference, Any]:
    disp = _dispatcher(sink, **kw)
    return TracedInference(host or _Host(), disp, host="http://127.0.0.1:11435"), disp


def test_the_sink_satisfies_the_port() -> None:
    assert isinstance(_Sink(), ModelTracePort)


def test_one_record_per_generate_with_job_context() -> None:
    sink = _Sink()
    traced, disp = _traced(sink)
    with job_context(job_id="j1", workflow_type="spec_audit", repo_slug="alos"):
        reply = traced.generate(
            "qwen", "hello", options={"num_ctx": 8192, "num_predict": 512}, timeout=5
        )
    disp.flush()
    assert reply.text == "answer"
    (call,) = sink.calls
    assert (call.kind, call.model, call.prompt, call.answer) == (
        "generate",
        "qwen",
        "hello",
        "answer",
    )
    assert (call.tokens_in, call.tokens_out, call.num_ctx, call.num_predict) == (7, 3, 8192, 512)
    assert (call.job_id, call.workflow_type, call.repo_slug) == ("j1", "spec_audit", "alos")
    assert (
        call.host == "http://127.0.0.1:11435"
        and call.error is None
        and call.latency >= timedelta(0)
    )


def test_job_context_ends_with_the_block() -> None:
    sink = _Sink()
    traced, disp = _traced(sink)
    with job_context(job_id="j1"):
        pass
    traced.embed("nomic", "text", timeout=5)
    disp.flush()
    assert sink.calls[0].kind == "embed" and sink.calls[0].job_id is None


def test_scenario_the_inner_call_fails() -> None:
    """Given the model host returns HTTP 500, one record carries the error, the caller sees it."""
    sink = _Sink()
    boom = RuntimeError("Ollama HTTP 500")
    traced, disp = _traced(sink, _Host(error=boom))
    with pytest.raises(RuntimeError) as caught:
        traced.generate("qwen", "hello", options={}, timeout=5)
    disp.flush()
    assert caught.value is boom
    assert len(sink.calls) == 1 and sink.calls[0].error == "RuntimeError: Ollama HTTP 500"


def test_a_raising_sink_never_reaches_the_caller_and_is_counted() -> None:
    counter = _Counter()
    traced, disp = _traced(_Sink(fail=True), telemetry=counter)
    assert traced.generate("qwen", "hello", options={}, timeout=5).text == "answer"
    disp.flush()
    assert counter.counts == {"alos_model_trace_dropped_total": 1.0}


def test_a_full_queue_drops_and_counts_without_blocking() -> None:
    gate, counter = threading.Event(), _Counter()
    sink = _Sink(gate=gate)
    traced, disp = _traced(sink, telemetry=counter, maxsize=1)
    for _ in range(4):
        traced.generate("qwen", "hello", options={}, timeout=5)
    gate.set()
    disp.flush()
    assert counter.counts["alos_model_trace_dropped_total"] >= 2
    assert len(sink.calls) + counter.counts["alos_model_trace_dropped_total"] == 4


def test_chat_records_messages_schema_and_raw_reply() -> None:
    sink = _Sink()
    disp = _dispatcher(sink)
    traced = TracedChatModel(_Chat(), disp)
    msgs = [{"role": "user", "content": "renew the passport"}]
    traced.chat(msgs, schema={"type": "object"})
    disp.flush()
    (call,) = sink.calls
    assert call.kind == "chat" and call.answer == '{"x": 1}' and call.model == "m"
    assert call.messages == (("user", "renew the passport"),)
    assert call.schema == '{"type": "object"}'


def test_truncated_follows_done_reason_length() -> None:
    sink = _Sink()
    traced, disp = _traced(sink, _Host(done_reason="length"))
    traced.generate("qwen", "hello", options={}, timeout=5)
    disp.flush()
    assert sink.calls[0].truncated is True
    assert (
        ModelCall(
            kind=ModelCallKind.GENERATE, model="m", started_at=_T0, latency=timedelta(0)
        ).truncated
        is False
    )


def test_close_delivers_the_queue_then_stops_the_worker() -> None:
    sink, before = _Sink(), set(threading.enumerate())
    disp = TraceDispatcher(sink)
    disp.submit(_embed())
    disp.close()
    assert len(sink.calls) == 1
    assert not [t for t in set(threading.enumerate()) - before if t.name == "alos-model-trace"]


def test_drops_are_published_off_the_callers_thread() -> None:
    seen: list[str] = []

    class _ThreadSpy(_Counter):
        def inc_counter(self, name: str, amount: float = 1.0, labels: Any = None) -> float:
            seen.append(threading.current_thread().name)
            return super().inc_counter(name, amount, labels)

    gate, counter = threading.Event(), _ThreadSpy()
    sink = _Sink(gate=gate)
    disp = _dispatcher(sink, telemetry=counter, maxsize=1)
    for _ in range(4):
        disp.submit(_embed())
    assert seen == []
    gate.set()
    disp.flush()
    assert seen and set(seen) == {"alos-model-trace"}


def test_a_failing_sink_logs_its_cause_once_at_warning(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = logging.getLogger("alos.adapters.outbound.tracing.decorators")
    monkeypatch.setattr(log, "disabled", False)
    log.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.DEBUG, logger=log.name):
            disp = _dispatcher(_Sink(fail=True))
            disp.submit(_embed())
            disp.submit(_embed())
            disp.flush()
    finally:
        log.removeHandler(caplog.handler)
    records = list({id(r): r for r in caplog.records}.values())
    assert [r.levelno for r in records] == [logging.WARNING, logging.DEBUG]
    assert records[0].exc_info is not None and "sink down" in str(records[0].exc_info[1])


def test_flush_publishes_a_drop_the_worker_has_not_seen() -> None:
    counter = _Counter()
    disp = _dispatcher(_Sink(), telemetry=counter)
    disp._overflow = 1  # a drop tallied after the worker's last publish
    disp.flush()
    assert counter.counts == {"alos_model_trace_dropped_total": 1.0}
