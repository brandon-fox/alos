"""Pytest meta test for SpecKit specification directory layout and ADR adherence."""

import re
from pathlib import Path

import pytest


@pytest.mark.meta
def test_spec_directory_structure_and_adr_links() -> None:
    repo_root = Path(__file__).resolve().parent.parent.parent
    specs_dir = repo_root / "specs"
    adr_dir = repo_root / "docs" / "adr"

    assert specs_dir.exists(), "specs/ directory must exist"

    allowed_non_spec_dirs = {"personas"}
    spec_dirs = [
        d for d in specs_dir.iterdir() if d.is_dir() and d.name not in allowed_non_spec_dirs
    ]

    assert len(spec_dirs) > 0, "At least one spec directory must exist under specs/"

    seen_numbers: dict[str, str] = {}
    errors: list[str] = []

    for d in spec_dirs:
        dir_name = d.name

        # 1. 3-digit NNN-feature format check
        match = re.match(r"^(\d{3})-[a-z0-9-]+$", dir_name)
        if not match:
            errors.append(f"Directory '{dir_name}' must follow 3-digit 'NNN-feature-name' format.")
            continue

        num = match.group(1)
        if num in seen_numbers:
            prev = seen_numbers[num]
            errors.append(
                f"Duplicate spec index '{num}' in '{dir_name}' (conflicts with '{prev}')."
            )
        else:
            seen_numbers[num] = dir_name

        # 2. Required files check
        required_files = ["spec.md", "plan.md", "tasks.md", "checklists/requirements.md"]
        for req_file in required_files:
            file_path = d / req_file
            if not file_path.exists():
                errors.append(f"Spec directory '{dir_name}' is missing required file '{req_file}'.")

        # 3. ADR Link & FR-XXX requirement verification
        spec_md = d / "spec.md"
        if spec_md.exists():
            content = spec_md.read_text(encoding="utf-8")
            adr_matches = re.findall(r"ADR[-\s]?(\d{4})", content)
            for adr_num in adr_matches:
                matching_adrs = list(adr_dir.glob(f"{adr_num}-*.md"))
                if not matching_adrs:
                    errors.append(
                        f"Spec '{dir_name}' references ADR {adr_num}, "
                        f"but no matching ADR file found in docs/adr/."
                    )

    assert not errors, "SpecKit adherence validation failed:\n" + "\n".join(errors)


@pytest.mark.meta
def test_cross_platform_traceability_generator() -> None:
    """FR-010: Verify cross-platform Python traceability generator scans specs & FR-XXX IDs."""
    import importlib.util

    repo_root = Path(__file__).resolve().parent.parent.parent
    script_path = repo_root / "scripts" / "traceability.py"
    spec = importlib.util.spec_from_file_location("traceability_mod", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    markdown, stats = mod.generate_traceability(repo_root)
    assert stats["specs"] >= 35
    assert stats["frs"] >= 50
    assert "035-parallel-testing-and-qa-matrix" in markdown
    assert "concurrency_and_parity.feature" in markdown


def test_traceability_reads_implementation_status_and_task_progress(tmp_path: Path) -> None:
    """A spec's Implementation line and tasks.md checkboxes appear in its row."""
    import importlib.util

    repo_root = Path(__file__).resolve().parent.parent.parent
    script_path = repo_root / "scripts" / "traceability.py"
    spec = importlib.util.spec_from_file_location("traceability_impl_mod", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    built = tmp_path / "specs" / "001-thing-built"
    built.mkdir(parents=True)
    (built / "spec.md").write_text("# T\n\n**Implementation**: Built (runs nightly)\n")
    (built / "tasks.md").write_text("- [x] one\n- [X] two\n- [ ] three\n")
    bare = tmp_path / "specs" / "002-thing-bare"
    bare.mkdir()
    (bare / "spec.md").write_text("# T\n\n**Status**: Active\n")

    markdown, stats = mod.generate_traceability(tmp_path)

    assert "| [001-thing-built](../specs/001-thing-built/) | built | yes | no | 2/3 |" in markdown
    assert "| [002-thing-bare](../specs/002-thing-bare/) | unset | yes | no | none |" in markdown
    assert "1 built, 0 partial, 0 scaffold, 1 unset" in markdown
    assert stats["impl_built"] == 1 and stats["impl_unset"] == 1
