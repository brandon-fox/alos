"""Use case: formulate candidate BaseAction drafts via a local chat model or the rule registry.

Spec: specs/040-local-model-brain/spec.md (FR-4007, FR-4008)
"""

from __future__ import annotations

import logging
from contextlib import nullcontext
from datetime import date
from typing import Any

from pydantic import TypeAdapter

from alos.application.ports.outbound import ChatModelPort, TelemetryPort
from alos.domain.models.actions import ActionUnion, BaseAction
from alos.domain.models.context import ContextPayload as _Ctx
from alos.domain.services.draft_builder import ActionDraftStrategyRegistry as _Reg

logger = logging.getLogger(__name__)
_ACTIONS: TypeAdapter[Any] = TypeAdapter(ActionUnion)


def _require_action_type(schema: dict[str, Any]) -> dict[str, Any]:
    """Mark the discriminator required: its Literal default otherwise lets a model omit it."""
    for member in schema.get("$defs", {}).values():
        if "action_type" in member.get("properties", {}):
            req = member.setdefault("required", [])
            if "action_type" not in req:
                req.insert(0, "action_type")
    return schema


_SCHEMA: dict[str, Any] = _require_action_type(_ACTIONS.json_schema())
_SYSTEM = (
    "You are the planner of a local personal assistant. Turn the request into exactly one "
    "action that matches the JSON schema. Use only facts from the request and the context. "
    "Times are ISO 8601 local time. If an evaluator critique is given, fix what it names."
)
_DOCS, _DOC_CHARS, _RULES = 3, 600, 10


def _prompt(query: str, ctx: _Ctx | None, critique: str | None) -> str:
    parts = [f"Today: {date.today().isoformat()}", f"Request: {query}"]
    if ctx is not None:
        rules = [*ctx.preferences, *ctx.corrections][:_RULES]
        if rules:
            parts.append("User rules:\n" + "\n".join(f"- {r}" for r in rules))
        docs = [f"[{d.file_name}] {d.content[:_DOC_CHARS]}" for d in ctx.rag_docs[:_DOCS]]
        if docs:
            parts.append("Vault context:\n" + "\n\n".join(docs))
    if critique:
        parts.append(f"Evaluator critique of the previous draft: {critique}")
    return "\n\n".join(parts)


class PlanActionUseCase:
    """Draft one BaseAction: chat model first when wired, keyword registry as the fallback."""

    def __init__(
        self,
        registry: _Reg | None = None,
        tracer: TelemetryPort | None = None,
        llm: ChatModelPort | None = None,
    ) -> None:
        self._registry, self._tracer, self.llm = registry or _Reg.default(), tracer, llm

    def _model_draft(self, query: str, ctx: _Ctx | None, critique: str | None) -> Any:
        if self.llm is None:
            return None
        msgs = [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": _prompt(query, ctx, critique)},
        ]
        try:
            reply = self.llm.chat(msgs, schema=_SCHEMA)
            return _ACTIONS.validate_json(reply.content)
        except (RuntimeError, OSError, ValueError) as exc:
            logger.warning("Planner model draft failed, using keyword registry: %s", exc)
            if self._tracer is not None:
                self._tracer.inc_counter("planner.llm_fallback")
            return None

    def execute(
        self, user_query: str, context: _Ctx | None = None, critique_feedback: str | None = None
    ) -> BaseAction:
        """Generate an immutable BaseAction draft incorporating optional critique."""
        with self._tracer.span("PlanActionUseCase.execute") if self._tracer else nullcontext():
            draft = self._model_draft(user_query, context, critique_feedback)
            if isinstance(draft, BaseAction):
                return draft
            return self._registry.build_draft(user_query, critique_feedback)
