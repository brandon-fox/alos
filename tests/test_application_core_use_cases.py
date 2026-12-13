"""RED-first unit tests for Ring 2 CQRS ports and the context use case."""

from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import MagicMock

from alos.application import ports
from alos.application import use_cases as uc
from alos.domain.models.context import RAGDocument


def test_core_use_cases_and_port_protocols() -> None:
    """AssembleContext reads the vault and memory through pure ports."""
    t = MagicMock(spec=ports.TelemetryPort)
    t.span.return_value = nullcontext()
    vault = MagicMock(spec=ports.VaultRepositoryPort)
    p5, q = "No meetings scheduled after 5:00 PM", "Schedule meeting Team Sync"
    vault.read_profile.return_value = {"name": "Alex"}
    vault.read_list.side_effect = lambda f: [p5] if "pref" in f else []
    vault.collect_wiki_links.return_value = ["[[Projects]]"]
    mem = MagicMock(spec=ports.MemoryStorePort)
    mem.search.return_value = [RAGDocument(file_name="n", file_path="n", content="c", score=0.9)]
    c_uc = uc.AssembleContextUseCase(vault, mem, t)
    assert isinstance(t, ports.TelemetryPort) and isinstance(c_uc, ports.AssembleContextHandler)
    ctx = c_uc.execute(q)
    assert ctx.profile["name"] == "Alex" and len(ctx.rag_docs) == 1 and ctx.preferences == [p5]
    assert not uc.AssembleContextUseCase(vault).execute("hi").rag_docs
