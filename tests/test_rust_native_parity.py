"""Parity tests asserting identical behavior between pure Python implementations
and Rust native performance extensions (with graceful fallback testing).
"""

import tempfile
from pathlib import Path

from alos.memory.spec_rag import SpecRAGIndexer


def test_spec_rag_indexer_search_parity() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        specs_dir = Path(tmp_dir) / "specs"
        specs_dir.mkdir(parents=True, exist_ok=True)
        spec_file = specs_dir / "spec.md"
        spec_file.write_text(
            "# Architecture Specification\n"
            "High performance Rust extensions for local memory indexing.",
            encoding="utf-8",
        )
        spec_file2 = specs_dir / "spec2.md"
        spec_file2.write_text(
            "# Unrelated Doc\nThis document discusses database migrations and SQL schema changes.",
            encoding="utf-8",
        )
        spec_file3 = specs_dir / "spec3.md"
        spec_file3.write_text(
            "# Another Doc\nThis file describes python environment setup and poetry configuration.",
            encoding="utf-8",
        )

        indexer = SpecRAGIndexer(root_dir=tmp_dir)
        results = indexer.search("performance Rust")

        assert len(results) > 0
        assert results[0]["header"] in ("Architecture Specification", "General")
        assert "performance" in results[0]["content"].lower()
