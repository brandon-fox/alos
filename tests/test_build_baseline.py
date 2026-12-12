"""git apply through the baseline helper keeps LF patches intact on every OS.

Spec: specs/039-self-correcting-build-executor/spec.md (FR-3901)
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from alos.swarm.build import baseline

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is required")

PATCH = (
    "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n"
    " def add(a, b):\n-    return a - b\n+    return a + b\n"
)


def test_an_lf_patch_applies_to_an_lf_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_bytes(b"def add(a, b):\n    return a - b\n")
    for args in (("init", "-q"), ("config", "core.autocrlf", "false")):
        assert baseline.git(repo, *args)[0] == 0

    result = baseline.apply_diff(repo, PATCH)

    assert result.passed, result.output
    assert (repo / "calc.py").read_bytes() == b"def add(a, b):\n    return a + b\n"
