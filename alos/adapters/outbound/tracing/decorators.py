"""Record every model call through ``ModelTracePort`` without touching its callers.

Spec: specs/042-model-call-tracing/spec.md (FR-4201, FR-4202, FR-4203)
"""

from __future__ import annotations

import contextlib
import json
import logging
import queue
import threading
import time
from collections.abc import Iterator
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from alos.application.ports.outbound import ChatModelPort, ModelTracePort, TelemetryPort
from alos.application.ports.swarm import InferencePort
from alos.domain.inference import JobResult, ModelCall, ModelCallKind
from alos.domain.models.chat import ChatReply

DROPPED_METRIC = "alos_model_trace_dropped_total"
_log = logging.getLogger(__name__)


class _JobTags(NamedTuple):
    job_id: str | None = None
    workflow_type: str | None = None
    repo_slug: str | None = None


_NO_JOB = _JobTags()
_JOB: ContextVar[_JobTags | None] = ContextVar("alos_trace_job", default=None)


@contextlib.contextmanager
def job_context(
    *, job_id: str | None = None, workflow_type: str | None = None, repo_slug: str | None = None
) -> Iterator[None]:
    """Tag every model call made inside the block with the job it serves."""
    token = _JOB.set(_JobTags(job_id, workflow_type, repo_slug))
    try:
        yield
    finally:
        _JOB.reset(token)


class TraceDispatcher:
    """Hands calls to the sink on one worker thread; a full queue or a sink error drops the call.

    Tracing must never fail or slow a job (FR-4203): ``submit`` never blocks or raises.
    """

    def __init__(
        self, sink: ModelTracePort, telemetry: TelemetryPort | None = None, maxsize: int = 1000
    ) -> None:
        self._sink, self._telemetry = sink, telemetry
        self._queue: queue.Queue[ModelCall | None] = queue.Queue(maxsize=maxsize)
        self._overflow, self._overflow_lock = 0, threading.Lock()
        self._failures = 0
        self._worker = threading.Thread(target=self._drain, name="alos-model-trace", daemon=True)
        self._worker.start()

    def submit(self, call: ModelCall) -> None:
        """Queue ``call`` for the sink, or note it as dropped when the queue is full.

        The drop is only tallied here; the worker publishes it, so a slow telemetry write
        never holds up the model caller.
        """
        try:
            self._queue.put_nowait(call)
        except queue.Full:
            with self._overflow_lock:
                self._overflow += 1

    def flush(self, timeout: float = 5.0) -> None:
        """Wait until every queued call has reached the sink or been dropped."""
        deadline = time.monotonic() + timeout
        while self._queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.005)
        self._publish_overflow()  # a drop tallied after the worker's last publish

    def close(self, timeout: float = 5.0) -> None:
        """Deliver what is queued, then stop the worker thread."""
        with contextlib.suppress(queue.Full):
            self._queue.put(None, timeout=timeout)
        self._worker.join(timeout)

    def _drain(self) -> None:
        while True:
            call = self._queue.get()
            try:
                if call is None:
                    return
                self._sink.record(call)
            except Exception:  # FR-4203: any sink failure is counted and dropped
                self._sink_failed()
            finally:
                self._publish_overflow()
                self._queue.task_done()

    def _publish_overflow(self) -> None:
        with self._overflow_lock:
            count, self._overflow = self._overflow, 0
        if count:
            self._dropped(count)

    def _sink_failed(self) -> None:
        # The first failure logs its traceback; repeats go to debug so a dead sink can't flood.
        level = logging.DEBUG if self._failures else logging.WARNING
        self._failures += 1
        with contextlib.suppress(Exception):
            _log.log(level, "model trace dropped: sink failed", exc_info=True)
        self._dropped(1)

    def _dropped(self, count: int) -> None:
        if self._telemetry is None:
            return
        try:
            self._telemetry.inc_counter(DROPPED_METRIC, float(count))
        except Exception:  # FR-4203: a telemetry failure never reaches the model caller
            with contextlib.suppress(Exception):
                _log.debug("model trace drop count not published", exc_info=True)


def _call(
    kind: ModelCallKind, model: str, started: datetime, t0: float, **fields: Any
) -> ModelCall:
    job = _JOB.get() or _NO_JOB
    return ModelCall(
        kind=kind,
        model=model,
        started_at=started,
        latency=timedelta(seconds=time.perf_counter() - t0),
        job_id=job.job_id,
        workflow_type=job.workflow_type,
        repo_slug=job.repo_slug,
        **fields,
    )


def _from_result(result: JobResult) -> dict[str, Any]:
    return {
        "answer": result.text,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "done_reason": result.done_reason,
    }


def _error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


class TracedInference:
    """``InferencePort`` decorator: one ``ModelCall`` per generate or embed, success or error."""

    def __init__(self, inner: InferencePort, dispatcher: TraceDispatcher, host: str = "") -> None:
        self._inner, self._dispatcher, self._host = inner, dispatcher, host

    def generate(self, model: str, prompt: str, *, options: dict[str, Any], **kw: Any) -> JobResult:
        """Run the inner generate and record it."""
        fields: dict[str, Any] = {
            "host": self._host,
            "prompt": prompt,
            "num_ctx": options.get("num_ctx"),
            "num_predict": options.get("num_predict"),
        }
        if kw.get("schema") is not None:
            fields["schema"] = json.dumps(kw["schema"], sort_keys=True)
        return self._run(
            ModelCallKind.GENERATE,
            model,
            fields,
            lambda: self._inner.generate(model, prompt, options=options, **kw),
        )

    def embed(self, model: str, text: str, **kw: Any) -> JobResult:
        """Run the inner embed and record it."""
        return self._run(
            ModelCallKind.EMBED,
            model,
            {"host": self._host, "prompt": text},
            lambda: self._inner.embed(model, text, **kw),
        )

    def _run(self, kind: ModelCallKind, model: str, fields: dict[str, Any], fn: Any) -> JobResult:
        started, t0 = datetime.now(UTC), time.perf_counter()
        try:
            result: JobResult = fn()
        except Exception as exc:
            self._dispatcher.submit(_call(kind, model, started, t0, error=_error(exc), **fields))
            raise
        self._dispatcher.submit(_call(kind, model, started, t0, **fields, **_from_result(result)))
        return result


class TracedChatModel:
    """``ChatModelPort`` decorator: records the messages, schema and raw reply of each chat."""

    def __init__(self, inner: ChatModelPort, dispatcher: TraceDispatcher, host: str = "") -> None:
        self._inner, self._dispatcher, self._host = inner, dispatcher, host

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        schema: dict[str, Any] | None = None,
    ) -> ChatReply:
        """Run the inner chat and record it."""
        fields: dict[str, Any] = {
            "host": self._host,
            "messages": tuple((m.get("role", ""), m.get("content", "")) for m in messages),
            "schema": None if schema is None else json.dumps(schema, sort_keys=True),
        }
        started, t0 = datetime.now(UTC), time.perf_counter()
        try:
            reply = self._inner.chat(messages, model=model, schema=schema)
        except Exception as exc:
            self._dispatcher.submit(
                _call(ModelCallKind.CHAT, model or "", started, t0, error=_error(exc), **fields)
            )
            raise
        self._dispatcher.submit(
            _call(ModelCallKind.CHAT, reply.model, started, t0, answer=reply.content, **fields)
        )
        return reply
