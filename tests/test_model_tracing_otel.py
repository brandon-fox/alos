"""OTel GenAI sink for model calls (spec 042 T006: FR-4205, FR-4208)."""

from __future__ import annotations

import dataclasses
import json
import logging
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("opentelemetry.sdk", reason="the trace dependency group is not installed")

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode

from alos.adapters.outbound.tracing import otel_tracer
from alos.adapters.outbound.tracing.otel import OtelModelTracer
from alos.domain.inference import ModelCall, ModelCallKind


def _record(call: ModelCall) -> tuple[ReadableSpan, str | None]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    span_id = OtelModelTracer(provider).record(call)
    (span,) = exporter.get_finished_spans()
    return span, span_id


_BASE = ModelCall(
    kind=ModelCallKind.GENERATE,
    model="qwen3:8b",
    started_at=datetime.fromtimestamp(1_765_500_000.5, tz=UTC),
    latency=timedelta(milliseconds=250),
    host="127.0.0.1:11435",
    prompt="say hi",
    answer="hi",
    tokens_in=12,
    tokens_out=3,
    num_ctx=8192,
    num_predict=512,
    done_reason="stop",
    job_id="job-7",
    workflow_type="code_review",
    repo_slug="alos",
)


def _generate(**overrides: Any) -> ModelCall:
    return dataclasses.replace(_BASE, **overrides)


def test_a_generate_call_becomes_one_genai_client_span() -> None:
    span, span_id = _record(_generate())
    attrs = span.attributes or {}
    assert span.name == "text_completion qwen3:8b"
    assert span.kind is SpanKind.CLIENT
    assert span_id == format(span.context.span_id, "016x")
    assert attrs["gen_ai.operation.name"] == "text_completion"
    assert attrs["gen_ai.request.model"] == "qwen3:8b"
    assert attrs["gen_ai.usage.input_tokens"] == 12
    assert attrs["gen_ai.usage.output_tokens"] == 3
    assert attrs["gen_ai.response.finish_reasons"] == ("stop",)
    assert attrs["alos.job_id"] == "job-7"
    assert attrs["alos.truncated"] is False


def test_the_span_keeps_the_calls_own_timestamps() -> None:
    span, _ = _record(_generate())
    assert span.start_time == 1_765_500_000_500_000_000
    assert span.end_time == span.start_time + 250_000_000


def test_a_length_stop_is_filterable_as_truncated() -> None:
    span, _ = _record(_generate(done_reason="length"))
    assert (span.attributes or {})["alos.truncated"] is True


def test_an_error_marks_the_span_failed() -> None:
    span, _ = _record(_generate(answer="", done_reason=None, error="TimeoutError: read timed out"))
    assert span.status.status_code is StatusCode.ERROR
    assert (span.attributes or {})["error.type"] == "TimeoutError"


def test_prompt_and_answer_text_ride_on_the_span_for_phoenix() -> None:
    msgs = (("system", "be brief"), ("user", "hi"))
    call = _generate(kind=ModelCallKind.CHAT, prompt="", messages=msgs)
    attrs = _record(call)[0].attributes or {}
    sent = json.loads(str(attrs["gen_ai.input.messages"]))
    assert [m["role"] for m in sent] == ["system", "user"]
    assert sent[1]["parts"][0]["content"] == "hi"
    assert json.loads(str(attrs["gen_ai.output.messages"]))[0]["parts"][0]["content"] == "hi"
    assert attrs["output.value"] == "hi"


def test_unknown_fields_are_left_off_the_span() -> None:
    attrs = _record(_generate(job_id=None, tokens_out=None))[0].attributes or {}
    assert "alos.job_id" not in attrs
    assert "gen_ai.usage.output_tokens" not in attrs


def test_without_the_trace_group_the_sink_is_skipped_with_one_log_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setitem(sys.modules, "alos.adapters.outbound.tracing.otel", None)
    # Other tests reconfigure the "alos" loggers (no propagation, dictConfig), so listen directly.
    log = logging.getLogger("alos.adapters.outbound.tracing")
    monkeypatch.setattr(log, "disabled", False)
    log.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger=log.name):
            assert otel_tracer("http://127.0.0.1:6006") is None
    finally:
        log.removeHandler(caplog.handler)
    # The handler can see one record twice (directly and through the root), so count records.
    lines = {id(record): record.getMessage() for record in caplog.records}
    assert len(lines) == 1
    assert "trace" in next(iter(lines.values()))
