"""Driven local LLM inference and embedding adapters.

Exports load on first use, so importing ``ollama_host`` (stdlib only, used by the stage 1
dispatcher) does not pull in the planner adapter's pydantic models.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .ollama_adapter import OllamaLLMAdapter as OllamaLLMAdapter
    from .ollama_embedder import OllamaEmbedder as OllamaEmbedder

_EXPORTS = {"OllamaLLMAdapter": ".ollama_adapter", "OllamaEmbedder": ".ollama_embedder"}
__all__ = ["OllamaEmbedder", "OllamaLLMAdapter"]


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(_EXPORTS[name], __name__), name)
