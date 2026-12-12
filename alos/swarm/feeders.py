"""Spec 029 stage 3 feeders. Feeder 1 (Brain): a vault index with related notes.

Spec: specs/040-local-model-brain/spec.md (FR-4003..FR-4005), specs/029-local-swarm-dispatcher

A feeder is a script, not a model. ``build`` walks the vault, embeds the notes (vectors are
cached by content hash), ranks related notes by cosine similarity and writes a stage 1 run
folder with one ``prose`` job per changed note. The dispatcher drains it. ``collect`` writes
one index note per ``ok`` result under ``Bus/Index/`` and records that note's hash, so a note
is queued again only when its content changes or its last job did not finish ``ok``.

Usage:
    python -m alos.swarm.feeders brain build <vault> <run folder>
    python -m alos.swarm.feeders brain collect <vault> <run folder>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from alos.domain.services.similarity import top_related

BUS, INDEX = "Bus", "Index"
MAX_EMBED_CHARS = 8000
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
PROMPT = """You index one note from a personal Obsidian vault.
Return JSON with:
- "summary": two or three plain sentences on what the note is about and why it matters.
- "tags": three to six short lowercase topic tags, no "#", no spaces (use hyphens).
Use only what the note says. Do not invent facts.
"""
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "tags"],
}


class Embedder(Protocol):
    """Anything with EmbedderPort's ``embed``."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text."""
        ...


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8-sig"))
    return loaded


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def vault_notes(vault: Path) -> dict[str, str]:
    """Every Markdown note by vault-relative POSIX path, skipping Bus/ and hidden folders."""
    notes: dict[str, str] = {}
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault)
        if rel.parts[0] == BUS or any(p.startswith(".") for p in rel.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if text.strip():
            notes[rel.as_posix()] = text
    return notes


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _job_id(rel: str, digest: str) -> str:
    return f"{_UNSAFE.sub('_', rel.removesuffix('.md'))[:60]}-{digest[:8]}"


def _vectors(
    notes: dict[str, str], hashes: dict[str, str], cache: dict[str, Any], embedder: Embedder
) -> dict[str, list[float]]:
    """Reuse cached vectors whose hash still matches; embed the rest in one call."""
    stale = [rel for rel in notes if cache.get(rel, {}).get("hash") != hashes[rel]]
    fresh = embedder.embed([notes[rel][:MAX_EMBED_CHARS] for rel in stale]) if stale else []
    for rel, vec in zip(stale, fresh, strict=True):
        cache[rel] = {"hash": hashes[rel], "vec": vec}
    for rel in list(cache):
        if rel not in notes:
            del cache[rel]
    return {rel: cache[rel]["vec"] for rel in notes}


def _write_run(run_dir: Path, notes: dict[str, str], meta: dict[str, Any]) -> None:
    (run_dir / "inputs").mkdir(parents=True, exist_ok=True)
    (run_dir / "prompts").mkdir(exist_ok=True)
    (run_dir / "prompts" / "brain_index.md").write_text(PROMPT, encoding="utf-8")
    _write_json(run_dir / "schemas" / "brain_index.json", SCHEMA)
    jobs = []
    for job_id, info in meta.items():
        (run_dir / "inputs" / f"{job_id}.md").write_text(notes[info["note"]], encoding="utf-8")
        jobs.append(
            {
                "id": job_id,
                "class": "prose",
                "input": f"inputs/{job_id}.md",
                "prompt": "prompts/brain_index.md",
                "schema": "schemas/brain_index.json",
            }
        )
    manifest = {"run_id": run_dir.name, "defaults": {"max_tokens": 400}, "jobs": jobs}
    _write_json(run_dir / "manifest.json", manifest)
    _write_json(run_dir / "feeder.json", meta)


def build_brain_run(
    vault: Path,
    run_dir: Path,
    state_path: Path,
    embedder: Embedder,
    *,
    k: int = 5,
    min_score: float = 0.3,
) -> int:
    """Write a run folder for every changed note and return the job count (0 writes nothing)."""
    notes = vault_notes(vault)
    hashes = {rel: _hash(text) for rel, text in notes.items()}
    state = _read_json(state_path)
    indexed: dict[str, str] = state.get("indexed", {})
    changed = [rel for rel in notes if indexed.get(rel) != hashes[rel]]
    cache: dict[str, Any] = state.get("vectors", {})
    vectors = _vectors(notes, hashes, cache, embedder)
    _write_json(state_path, {"indexed": indexed, "vectors": cache})
    if not changed:
        return 0
    meta: dict[str, Any] = {}
    for rel in changed:
        related = top_related(rel, vectors, k=k, min_score=min_score)
        meta[_job_id(rel, hashes[rel])] = {
            "note": rel,
            "hash": hashes[rel],
            "related": [{"note": name, "score": score} for name, score in related],
        }
    _write_run(run_dir, notes, meta)
    return len(meta)


def _link(rel: str) -> str:
    return f"[[{rel.removesuffix('.md')}]]"


def render_index_note(info: dict[str, Any], output: dict[str, Any]) -> str:
    """One index note: frontmatter, the unreviewed notice, summary, tags and related links."""
    tags = [f"#{str(t).strip().lstrip('#').replace(' ', '-')}" for t in output.get("tags", [])]
    related = [f"- {_link(r['note'])} ({r['score']:.2f})" for r in info["related"]]
    return "\n".join(
        [
            "---",
            f"source: {info['note']}",
            f"source_hash: {info['hash']}",
            f"generated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
            "reviewed: false",
            "---",
            "",
            "> Unreviewed local-model output (ALOS feeder 1). Related notes are by embedding "
            "similarity.",
            "",
            f"Source: {_link(info['note'])}",
            "",
            "## Summary",
            "",
            str(output.get("summary", "")).strip(),
            "",
            "## Tags",
            "",
            " ".join(t for t in tags if t != "#"),
            "",
            "## Related",
            "",
            *(related or ["- none above the similarity floor"]),
            "",
        ]
    )


def collect_brain_run(vault: Path, run_dir: Path, state_path: Path) -> list[Path]:
    """Write Bus/Index notes for ok results only; record their hashes. Returns paths written."""
    meta = _read_json(run_dir / "feeder.json")
    state = _read_json(state_path)
    indexed: dict[str, str] = state.setdefault("indexed", {})
    root = (vault / BUS / INDEX).resolve()
    written: list[Path] = []
    for job_id, info in meta.items():
        res = _read_json(run_dir / "out" / f"{job_id}.json")
        if res.get("status") != "ok" or not isinstance(res.get("output"), dict):
            continue
        target = (root / info["note"]).resolve()
        if not target.is_relative_to(root):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_index_note(info, res["output"]), encoding="utf-8")
        indexed[info["note"]] = info["hash"]
        written.append(target)
    _write_json(state_path, state)
    return written


def _default_embedder() -> Embedder:
    from alos.adapters.outbound.llm import OllamaEmbedder

    host = os.environ.get("ALOS_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    model = os.environ.get("ALOS_OLLAMA_EMBED_MODEL", "nomic-embed-text")
    return OllamaEmbedder(host, model)


def main(argv: list[str] | None = None) -> int:
    """CLI: ``brain build`` or ``brain collect``."""
    parser = argparse.ArgumentParser(prog="python -m alos.swarm.feeders")
    parser.add_argument("feeder", choices=["brain"])
    parser.add_argument("step", choices=["build", "collect"])
    parser.add_argument("vault", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--min-score", type=float, default=0.3)
    args = parser.parse_args(argv)
    home = Path(os.environ.get("ALOS_SWARM_HOME", str(Path.home() / "swarm")))
    state = home / "feeders" / "brain_state.json"
    if args.step == "build":
        n = build_brain_run(
            args.vault, args.run, state, _default_embedder(), k=args.k, min_score=args.min_score
        )
        print(f"queued {n} job(s)" + (f" in {args.run}" if n else ""))
        return 0
    written = collect_brain_run(args.vault, args.run, state)
    print(f"wrote {len(written)} index note(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
