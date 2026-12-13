from alos.memory.obsidian_graph import ObsidianGraphEngine
from alos.memory.obsidian_vault import ObsidianVaultParser


def test_obsidian_vault_parser_frontmatter_and_wikilinks(tmp_path):
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    note_content = """---
tags:
  - brain/memory
  - project/alos
author: Alex
created: 2026-08-01
---
# Personal Knowledge Base

This is a core memory note linking to [[USER_PROFILE]] and [[PREFERENCES#Rules]].
Also see [[Delta Airlines|Delta Flights]] for travel preferences.

> [!NOTE]
> Local-first memory rule.
"""
    (vault_dir / "knowledge.md").write_text(note_content, encoding="utf-8")

    parser = ObsidianVaultParser(vault_dir=str(vault_dir))
    notes = parser.parse_all()

    assert len(notes) >= 1
    target = next(n for n in notes if n.file_name == "knowledge.md")

    assert target.frontmatter["author"] == "Alex"
    assert "brain/memory" in target.tags
    assert "project/alos" in target.tags
    assert "USER_PROFILE" in target.wiki_links
    assert "PREFERENCES" in target.wiki_links
    assert "Delta Airlines" in target.wiki_links


def test_obsidian_graph_engine_neighborhood_traversal(tmp_path):
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    (vault_dir / "NoteA.md").write_text("Links to [[NoteB]]", encoding="utf-8")
    (vault_dir / "NoteB.md").write_text("Links to [[NoteC]]", encoding="utf-8")
    (vault_dir / "NoteC.md").write_text("Core node", encoding="utf-8")

    graph = ObsidianGraphEngine(vault_dir=str(vault_dir))
    neighborhood = graph.get_neighborhood(center_note="NoteA", depth=2)

    assert "NoteA" in neighborhood.nodes
    assert "NoteB" in neighborhood.nodes
    assert "NoteC" in neighborhood.nodes
