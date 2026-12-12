"""Tests for the local model brain: embeddings, feeder 1 and the model-backed planner.

Spec: specs/040-local-model-brain/spec.md (FR-4001..FR-4009)
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import alos.adapters.outbound.llm.ollama_adapter as ollama_mod
import alos.adapters.outbound.llm.ollama_embedder as embed_mod
import alos.domain.models.actions as act
from alos.adapters.outbound.llm import OllamaEmbedder, OllamaLLMAdapter
from alos.application import ports
from alos.application.use_cases import PlanActionUseCase
from alos.domain.models.chat import ChatReply
from alos.domain.models.context import ContextPayload, RAGDocument
from alos.domain.services.similarity import cosine, top_related
from alos.swarm import feeders

# --- FR-4001, FR-4002: embeddings -------------------------------------------------------


def test_embedder_batches_requests_and_keeps_order(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, body: dict[str, Any], timeout: float = 0) -> tuple[int, Any, str]:
        calls.append({"url": url, **body})
        return 200, {"embeddings": [[float(len(t))] for t in body["input"]]}, "OK"

    monkeypatch.setattr(embed_mod, "post_json", fake_post)
    emb = OllamaEmbedder(model="ollama/nomic-embed-text", batch_size=32)
    texts = ["x" * i for i in range(70)]
    vecs = emb.embed(texts)
    assert len(calls) == 3 and all(c["url"].endswith("/api/embed") for c in calls)
    assert calls[0]["model"] == "nomic-embed-text"
    assert vecs == [[float(i)] for i in range(70)]
    assert emb.embed([]) == []
    assert isinstance(emb, ports.EmbedderPort)


def test_embedder_raises_on_http_error_or_count_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed_mod, "post_json", lambda *a, **k: (500, {}, "boom"))
    with pytest.raises(RuntimeError, match="500"):
        OllamaEmbedder().embed(["a"])
    monkeypatch.setattr(embed_mod, "post_json", lambda *a, **k: (200, {"embeddings": []}, "OK"))
    with pytest.raises(RuntimeError, match="expected 1"):
        OllamaEmbedder().embed(["a"])


def test_mock_embedder_is_deterministic_and_topical() -> None:
    emb = OllamaEmbedder(mock_mode=True)
    garden, compost, tax = emb.embed(
        ["garden soil compost plants", "compost soil garden worms", "tax filing return deadline"]
    )
    assert emb.embed(["garden soil compost plants"])[0] == garden
    assert cosine(garden, compost) > cosine(garden, tax)
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_top_related_excludes_self_and_applies_k_and_floor() -> None:
    vecs = {"a": [1.0, 0.0], "b": [0.9, 0.1], "c": [0.0, 1.0], "d": [0.7, 0.7]}
    assert [n for n, _ in top_related("a", vecs, k=2)] == ["b", "d"]
    assert [n for n, _ in top_related("a", vecs, k=5, min_score=0.5)] == ["b", "d"]
    assert top_related("missing", vecs) == []


# --- FR-4003..FR-4005: feeder 1 ---------------------------------------------------------


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    (v / "Garden").mkdir(parents=True)
    (v / "Bus" / "Index").mkdir(parents=True)
    (v / ".obsidian").mkdir()
    (v / "Garden" / "beds.md").write_text("garden soil compost plants", encoding="utf-8")
    (v / "compost.md").write_text("compost soil garden worms", encoding="utf-8")
    (v / "taxes.md").write_text("tax filing return deadline", encoding="utf-8")
    (v / "Bus" / "Index" / "old.md").write_text("garden index", encoding="utf-8")
    (v / ".obsidian" / "x.md").write_text("garden config", encoding="utf-8")
    return v


class CountingEmbedder:
    def __init__(self) -> None:
        self.inner = OllamaEmbedder(mock_mode=True)
        self.seen: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.seen.extend(texts)
        return self.inner.embed(texts)


def _finish(run: Path, status: str = "ok") -> None:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    (run / "out").mkdir(exist_ok=True)
    for job in manifest["jobs"]:
        out = {"summary": f"About {job['id']}", "tags": ["garden", "#soil"]}
        res = {"id": job["id"], "status": status, "output": out if status == "ok" else None}
        (run / "out" / f"{job['id']}.json").write_text(json.dumps(res), encoding="utf-8")


def test_feeder_builds_a_dispatcher_run_for_changed_notes(tmp_path: Path) -> None:
    vault, run, state = _vault(tmp_path), tmp_path / "run1", tmp_path / "state.json"
    emb = CountingEmbedder()
    assert feeders.build_brain_run(vault, run, state, emb, k=1) == 3
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert {j["class"] for j in manifest["jobs"]} == {"prose"}
    meta = json.loads((run / "feeder.json").read_text(encoding="utf-8"))
    notes = {m["note"]: m for m in meta.values()}
    assert set(notes) == {"Garden/beds.md", "compost.md", "taxes.md"}
    assert [r["note"] for r in notes["Garden/beds.md"]["related"]] == ["compost.md"]
    for job in manifest["jobs"]:
        assert (run / job["prompt"]).is_file() and (run / job["schema"]).is_file()
        assert (run / job["input"]).read_text(encoding="utf-8").strip()
    assert len(emb.seen) == 3


def test_feeder_queues_only_changed_notes_and_reuses_vectors(tmp_path: Path) -> None:
    vault, state = _vault(tmp_path), tmp_path / "state.json"
    emb = CountingEmbedder()
    feeders.build_brain_run(vault, tmp_path / "run1", state, emb)
    _finish(tmp_path / "run1")
    written = feeders.collect_brain_run(vault, tmp_path / "run1", state)
    assert len(written) == 3
    assert feeders.build_brain_run(vault, tmp_path / "run2", state, emb) == 0
    assert not (tmp_path / "run2").exists()
    (vault / "taxes.md").write_text("tax filing extension", encoding="utf-8")
    emb.seen.clear()
    assert feeders.build_brain_run(vault, tmp_path / "run3", state, emb) == 1
    assert emb.seen == ["tax filing extension"]


def test_collector_writes_index_notes_under_bus_only(tmp_path: Path) -> None:
    vault, run, state = _vault(tmp_path), tmp_path / "run1", tmp_path / "state.json"
    feeders.build_brain_run(vault, run, state, CountingEmbedder(), k=1)
    _finish(run)
    written = feeders.collect_brain_run(vault, run, state)
    assert all(p.is_relative_to(vault / "Bus" / "Index") for p in written)
    note = (vault / "Bus" / "Index" / "Garden" / "beds.md").read_text(encoding="utf-8")
    assert "Unreviewed local-model output" in note
    assert "[[compost]]" in note and "#garden" in note and "##soil" not in note
    assert "source: Garden/beds.md" in note


def test_failed_jobs_are_queued_again(tmp_path: Path) -> None:
    vault, state = _vault(tmp_path), tmp_path / "state.json"
    feeders.build_brain_run(vault, tmp_path / "run1", state, CountingEmbedder())
    _finish(tmp_path / "run1", status="escalate")
    assert feeders.collect_brain_run(vault, tmp_path / "run1", state) == []
    assert feeders.build_brain_run(vault, tmp_path / "run2", state, CountingEmbedder()) == 3


def test_feeder_cli_build_and_collect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault, run = _vault(tmp_path), tmp_path / "run1"
    monkeypatch.setenv("ALOS_SWARM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(feeders, "_default_embedder", lambda: OllamaEmbedder(mock_mode=True))
    assert feeders.main(["brain", "build", str(vault), str(run)]) == 0
    _finish(run)
    assert feeders.main(["brain", "collect", str(vault), str(run)]) == 0
    assert (tmp_path / "home" / "feeders" / "brain_state.json").is_file()
    assert (vault / "Bus" / "Index" / "taxes.md").is_file()


# --- FR-4006..FR-4009: planner on a local model -----------------------------------------


class ScriptedChat:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        schema: dict[str, Any] | None = None,
    ) -> ChatReply:
        self.calls.append({"messages": messages, "schema": schema})
        nxt = self.answers.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return ChatReply(content=nxt, model=model or "scripted")


def _tracer() -> MagicMock:
    t = MagicMock(spec=ports.TelemetryPort)
    t.span.return_value = nullcontext()
    return t


def test_planner_uses_model_draft_with_context_and_critique() -> None:
    task = {"action_type": "todoist_create_task", "title": "Renew passport", "priority": 2}
    chat = ScriptedChat(json.dumps(task))
    ctx = ContextPayload(
        preferences=["No meetings after 5:00 PM"],
        rag_docs=[RAGDocument(file_name="p", file_path="p.md", content="Passport expires May")],
    )
    uc = PlanActionUseCase(tracer=_tracer(), llm=chat)
    draft = uc.execute("remind me to renew the passport", ctx, "Too vague")
    assert isinstance(draft, act.TodoistTaskCreate) and draft.title == "Renew passport"
    prompt = chat.calls[0]["messages"][-1]["content"]
    assert "Too vague" in prompt and "Passport expires May" in prompt and "5:00 PM" in prompt
    assert "todoist_create_task" in json.dumps(chat.calls[0]["schema"])
    assert isinstance(chat, ports.ChatModelPort)


@pytest.mark.parametrize(
    "answer", [RuntimeError("Ollama HTTP 500"), "not json", '{"action_type": "nope"}']
)
def test_planner_falls_back_to_registry_and_counts(answer: Any) -> None:
    t = _tracer()
    uc = PlanActionUseCase(tracer=t, llm=ScriptedChat(answer))
    draft = uc.execute("add a todoist task")
    assert isinstance(draft, act.TodoistTaskCreate)
    t.inc_counter.assert_called_once_with("planner.llm_fallback")


def test_planner_without_model_keeps_keyword_registry() -> None:
    assert isinstance(PlanActionUseCase().execute("look up rust"), act.WebSearchQuery)


def test_ollama_chat_sends_schema_as_format(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    def fake_post(url: str, body: dict[str, Any], timeout: float = 0) -> tuple[int, Any, str]:
        sent.update(body)
        return 200, {"message": {"content": "{}"}}, "OK"

    monkeypatch.setattr(ollama_mod, "post_json", fake_post)
    OllamaLLMAdapter().chat([{"role": "user", "content": "hi"}], schema={"type": "object"})
    assert sent["format"] == {"type": "object"} and sent["options"]["temperature"] == 0
    sent.clear()
    OllamaLLMAdapter().chat([{"role": "user", "content": "hi"}])
    assert "format" not in sent


def test_bootstrap_wires_model_only_outside_mock_mode(tmp_path: Path) -> None:
    from alos.config.bootstrap import BootstrapContainer
    from alos.config.settings import ALOSSettings

    vd = str(tmp_path)
    mock = BootstrapContainer.build(ALOSSettings(vault_dir=vd, telemetry_enabled=False))
    live = BootstrapContainer.build(
        ALOSSettings(vault_dir=vd, telemetry_enabled=False, mock_mode=False)
    )
    assert mock.plan_action.llm is None
    assert isinstance(live.plan_action.llm, OllamaLLMAdapter)
