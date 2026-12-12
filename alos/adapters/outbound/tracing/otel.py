"""Model calls as OpenTelemetry GenAI spans, exported over OTLP/HTTP (spec 042 FR-4205).

Needs the ``trace`` dependency group. Import it through ``otel_tracer`` so a missing group
turns the sink off instead of failing the caller.
"""

from __future__ import annotations

import json

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode
from opentelemetry.util.types import AttributeValue

from alos.domain.inference import ModelCall, ModelCallKind

_OPERATION = {
    ModelCallKind.GENERATE: "text_completion",
    ModelCallKind.CHAT: "chat",
    ModelCallKind.EMBED: "embeddings",
}


class OtelModelTracer:
    """``ModelTracePort`` sink: one CLIENT span per call, on the call's own clock."""

    def __init__(self, provider: TracerProvider) -> None:
        self._provider = provider
        self._tracer = provider.get_tracer("alos.model_calls")

    @classmethod
    def from_endpoint(cls, endpoint: str) -> OtelModelTracer:
        """Export to an OTLP/HTTP collector such as Phoenix at ``endpoint`` (base URL)."""
        provider = TracerProvider(resource=Resource.create({"service.name": "alos"}))
        exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")
        provider.add_span_processor(BatchSpanProcessor(exporter))
        return cls(provider)

    def record(self, call: ModelCall) -> str:
        """Write ``call`` as one finished span and return its span id in hex."""
        operation = _OPERATION[call.kind]
        start = int(call.started_at.timestamp() * 1e9)
        span = self._tracer.start_span(
            f"{operation} {call.model}",
            kind=SpanKind.CLIENT,
            start_time=start,
            attributes=_attributes(call, operation),
        )
        if call.error:
            span.set_status(Status(StatusCode.ERROR, call.error))
        span.end(end_time=start + int(call.latency.total_seconds() * 1e9))
        return format(span.get_span_context().span_id, "016x")


def _attributes(call: ModelCall, operation: str) -> dict[str, AttributeValue]:
    sent = [{"role": role, "parts": [_text(content)]} for role, content in call.messages]
    if call.prompt:
        sent.append({"role": "user", "parts": [_text(call.prompt)]})
    finish = call.done_reason or ("error" if call.error else "stop")
    received = [{"role": "assistant", "parts": [_text(call.answer)], "finish_reason": finish}]
    attrs: dict[str, AttributeValue | None] = {
        "gen_ai.operation.name": operation,
        "gen_ai.provider.name": "ollama",
        "gen_ai.request.model": call.model,
        "gen_ai.request.max_tokens": call.num_predict,
        "gen_ai.usage.input_tokens": call.tokens_in,
        "gen_ai.usage.output_tokens": call.tokens_out,
        "gen_ai.response.finish_reasons": (call.done_reason,) if call.done_reason else None,
        "gen_ai.output.type": "json" if call.schema else None,
        "gen_ai.input.messages": json.dumps(sent),
        "gen_ai.output.messages": json.dumps(received),
        "server.address": call.host or None,
        "error.type": call.error.split(":", 1)[0] if call.error else None,
        # OpenInference keys: what Phoenix shows as a span's input and output.
        "openinference.span.kind": "EMBEDDING" if call.kind is ModelCallKind.EMBED else "LLM",
        "input.value": call.prompt or (call.messages[-1][1] if call.messages else None),
        "output.value": call.answer or None,
        "alos.truncated": call.truncated,
        "alos.num_ctx": call.num_ctx,
        "alos.schema": call.schema,
        "alos.job_id": call.job_id,
        "alos.workflow_type": call.workflow_type,
        "alos.repo_slug": call.repo_slug,
        "alos.prompt_version": call.prompt_version,
    }
    return {key: value for key, value in attrs.items() if value is not None}


def _text(content: str) -> dict[str, str]:
    return {"type": "text", "content": content}
