"""Publisher: API commit, branch naming, PR body, labels and the merge cap, on a fake GitHub.

Spec: specs/039-self-correcting-build-executor/spec.md (FR-3909, FR-3910, FR-3912)
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from alos.swarm.build import baseline, publish, risk

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is required")

SLUG = "octo/alos"
ITEM = {"id": "job 7", "title": "add() subtracts", "source_ref": "specs/x/spec.md#fr-1"}
BUILD = {
    "status": "passed",
    "attempts": [{"number": 1, "status": "tests_failed"}, {"number": 2, "status": "passed"}],
    "baseline_red": True,
    "triage": {"label": "mechanical"},
}


def run(repo: Path, *args: str) -> str:
    code, out = baseline.git(repo, *args)
    assert code == 0, out
    return out.strip()


@pytest.fixture
def worktree(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    root.mkdir()
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (root / "old.py").write_text("x = 1\n", encoding="utf-8")
    run(root, "init", "-q", "-b", "main")
    run(root, "config", "user.name", "t")
    run(root, "config", "user.email", "t@users.noreply.github.com")
    run(root, "config", "core.autocrlf", "true")
    run(root, "add", ".")
    run(root, "commit", "-q", "-m", "fixture")
    (root / "calc.py").write_bytes(b"def add(a, b):\r\n    return a + b\r\n")
    (root / "tests").mkdir()
    (root / "tests" / "test_calc.py").write_text("def test_add():\n    pass\n", encoding="utf-8")
    (root / "old.py").unlink()
    return root


class FakeGitHub:
    def __init__(self, open_prs: list[dict[str, Any]] | None = None) -> None:
        self.open_prs = open_prs or []
        self.calls: list[tuple[str, str, Any]] = []
        self.fail: dict[str, Exception] = {}

    def _maybe_fail(self, key: str) -> None:
        if key in self.fail:
            raise self.fail.pop(key)

    def rest(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        self.calls.append((method, path, body))
        self._maybe_fail(f"{method} {path.split('?', maxsplit=1)[0]}")
        if method == "GET" and "/pulls" in path:
            return self.open_prs
        if method == "POST" and path.endswith("/pulls"):
            return {"number": 42, "html_url": "https://github.com/octo/alos/pull/42"}
        return {}

    def graphql(self, query: str, variables: dict[str, Any]) -> Any:
        self.calls.append(("GRAPHQL", query, variables))
        self._maybe_fail("GRAPHQL")
        return {"createCommitOnBranch": {"commit": {"oid": "abc123", "url": "u"}}}


def low() -> risk.RiskResult:
    """LOW by config; the fixture's paths sit at the root, so a config names them LOW."""
    cfg = risk.RiskConfig(protected=(), high=(), low=("calc.py", "tests/", "old.py"))
    paths = ("calc.py", "tests/test_calc.py", "old.py")
    return risk.classify("".join(f"--- a/{p}\n+++ b/{p}\n" for p in paths), cfg)


def test_changed_files_reads_additions_and_deletions(worktree: Path) -> None:
    (worktree / "junk.log").write_text("tool output\n", encoding="utf-8")
    changes = publish.changed_files(worktree, ["calc.py", "tests/test_calc.py", "old.py"])
    added = {c["path"]: base64.b64decode(c["contents"]).decode() for c in changes.additions}
    assert added == {
        "calc.py": "def add(a, b):\n    return a + b\n",
        "tests/test_calc.py": "def test_add():\n    pass\n",
    }
    assert changes.deletions == ["old.py"]
    assert changes.base == run(worktree, "rev-parse", "HEAD")


def test_opens_a_pr_through_the_api(worktree: Path) -> None:
    gh = FakeGitHub()
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, low())
    assert res.status == "opened", res.reason
    assert res.pr_number == 42
    assert res.branch == "fix/loop-job_7"
    methods = [(m, p.split("?")[0]) for m, p, _ in gh.calls]
    assert methods == [
        ("GET", f"repos/{SLUG}/pulls"),
        ("POST", f"repos/{SLUG}/git/refs"),
        ("GRAPHQL", publish.CREATE_COMMIT),
        ("POST", f"repos/{SLUG}/pulls"),
        ("POST", f"repos/{SLUG}/issues/42/labels"),
    ]
    ref = gh.calls[1][2]
    assert ref == {"ref": "refs/heads/fix/loop-job_7", "sha": run(worktree, "rev-parse", "HEAD")}
    commit_input = gh.calls[2][2]["input"]
    assert commit_input["branch"] == {"repositoryNameWithOwner": SLUG, "branchName": res.branch}
    assert commit_input["expectedHeadOid"] == ref["sha"]
    assert commit_input["message"]["headline"] == "fix: add() subtracts"
    assert commit_input["fileChanges"]["deletions"] == [{"path": "old.py"}]
    pr = gh.calls[3][2]
    assert (
        pr["base"] == "main" and pr["head"] == res.branch and pr["title"] == "fix: add() subtracts"
    )
    assert "Attempts: 2" in pr["body"] and "LOW" in pr["body"] and "mechanical" in pr["body"]
    assert "specs/x/spec.md#fr-1" in pr["body"]
    assert str(worktree) not in pr["body"]
    assert gh.calls[4][2] == {"labels": ["alos-loop"]}


def test_feat_kind_and_protected_labels(worktree: Path) -> None:
    gh = FakeGitHub()
    cfg = risk.RiskConfig(protected=("calc.py",), high=(), low=("tests/", "old.py"))
    protected = risk.classify("--- a/calc.py\n+++ b/calc.py\n", cfg)
    res = publish.publish({**ITEM, "kind": "feat"}, BUILD, worktree, gh, SLUG, protected)
    assert res.branch == "feat/loop-job_7"
    assert res.labels == ("alos-loop", "do-not-merge")
    assert gh.calls[-1][2] == {"labels": ["alos-loop", "do-not-merge"]}
    assert "do-not-merge" in gh.calls[3][2]["body"]


def test_merge_cap_stops_before_any_write(worktree: Path) -> None:
    loop = {"labels": [{"name": "alos-loop"}]}
    gh = FakeGitHub([loop, loop, loop, {"labels": []}])
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, low())
    assert res.status == "merge_cap"
    assert [m for m, _, _ in gh.calls] == ["GET"]


def test_unreachable_github_waits_and_refused_call_fails(worktree: Path) -> None:
    gh = FakeGitHub()
    gh.fail["GET repos/octo/alos/pulls"] = publish.GitHubUnavailable("token expired")
    assert publish.publish(ITEM, BUILD, worktree, gh, SLUG, low()).status == "push_unavailable"
    gh = FakeGitHub()
    gh.fail["GRAPHQL"] = publish.GitHubError("expectedHeadOid mismatch")
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, low())
    assert res.status == "publish_failed"
    assert "expectedHeadOid" in res.reason


def test_existing_loop_branch_is_left_alone(worktree: Path) -> None:
    gh = FakeGitHub()
    gh.fail[f"POST repos/{SLUG}/git/refs"] = publish.GitHubError("Reference already exists")
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, low())
    assert res.status == "publish_failed"
    assert "already exists" in res.reason
    assert [c[0] for c in gh.calls] == ["GET", "POST"]


def test_leak_in_title_and_nothing_to_commit_and_bad_slug(tmp_path: Path, worktree: Path) -> None:
    gh = FakeGitHub()
    leaky = {**ITEM, "title": "fix for someone@" + "gmail.com"}
    assert publish.publish(leaky, BUILD, worktree, gh, SLUG, low()).status == "leak"
    assert gh.calls == []
    run(worktree, "add", "-A")
    run(worktree, "commit", "-q", "-m", "clean")
    assert publish.publish(ITEM, BUILD, worktree, gh, SLUG, low()).status == "no_changes"
    assert publish.publish(ITEM, BUILD, worktree, gh, "alos", low()).status == "publish_failed"


def test_gh_cli_sends_json_and_classifies_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[list[str], str]] = []

    def fake_run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        seen.append((cmd, kw["input"]))
        if "graphql" in cmd:
            out = json.dumps({"data": {"ok": 1}})
            return subprocess.CompletedProcess(cmd, 0, out, "")
        if "BAD" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "HTTP 422: Validation Failed")
        if "DOWN" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "error connecting to api.github.com")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(publish.shutil, "which", lambda _: "/bin/gh")
    monkeypatch.setattr(publish.subprocess, "run", fake_run)
    cli = publish.GhCli()
    assert cli.rest("POST", "repos/a/b/pulls", {"x": 1}) == {}
    assert seen[0][0][:4] == ["/bin/gh", "api", "--method", "POST"]
    assert json.loads(seen[0][1]) == {"x": 1}
    assert cli.graphql("query", {"v": 1}) == {"ok": 1}
    assert json.loads(seen[1][1]) == {"query": "query", "variables": {"v": 1}}
    with pytest.raises(publish.GitHubError, match="422"):
        cli.rest("GET", "BAD")
    with pytest.raises(publish.GitHubUnavailable):
        cli.rest("GET", "DOWN")
    monkeypatch.setattr(publish.shutil, "which", lambda _: None)
    with pytest.raises(publish.GitHubUnavailable, match="gh"):
        publish.GhCli().rest("GET", "x")


def test_graphql_errors_are_refusals(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        out = json.dumps({"errors": [{"message": "Head OID mismatch"}]})
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(publish.shutil, "which", lambda _: "/bin/gh")
    monkeypatch.setattr(publish.subprocess, "run", fake_run)
    with pytest.raises(publish.GitHubError, match="Head OID"):
        publish.GhCli().graphql("q", {})


def test_held_pr_opens_as_draft_and_closes_if_its_hold_label_fails(worktree: Path) -> None:
    held = risk.classify("--- a/calc.py\n+++ b/calc.py\n", risk.RiskConfig((), (), ()))
    assert "do-not-merge" in held.labels
    gh = FakeGitHub()
    gh.fail[f"POST repos/{SLUG}/issues/42/labels"] = publish.GitHubError("label refused")
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, held)
    assert res.status == "publish_failed"
    pr_body = next(b for m, p, b in gh.calls if m == "POST" and p.endswith("/pulls"))
    assert pr_body["draft"] is True
    assert gh.calls[-1] == ("PATCH", f"repos/{SLUG}/pulls/42", {"state": "closed"})


def test_a_test_that_writes_a_leak_into_a_listed_file_is_caught(worktree: Path) -> None:
    (worktree / "calc.py").write_text("# /" + "home/someone/x\n", encoding="utf-8")
    gh = FakeGitHub()
    res = publish.publish(ITEM, BUILD, worktree, gh, SLUG, low())
    assert res.status == "leak"
    assert gh.calls == []


def test_pathspec_characters_in_names_are_literal(worktree: Path) -> None:
    (worktree / "tests" / "[id].py").write_text("x = 1\n", encoding="utf-8")
    (worktree / "tests" / "i.py").write_text("x = 2\n", encoding="utf-8")
    changes = publish.changed_files(worktree, ["tests/[id].py"])
    assert [c["path"] for c in changes.additions] == ["tests/[id].py"]


def test_cap_counts_every_page(worktree: Path) -> None:
    loop = {"labels": [{"name": "alos-loop"}]}

    class Paged(FakeGitHub):
        def rest(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
            if method == "GET":
                self.calls.append((method, path, body))
                return [{"labels": []}] * 100 if path.endswith("&page=1") else [loop] * 3
            return super().rest(method, path, body)

    gh = Paged()
    assert publish.publish(ITEM, BUILD, worktree, gh, SLUG, low()).status == "merge_cap"
    assert len(gh.calls) == 2
