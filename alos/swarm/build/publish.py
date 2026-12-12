"""Publisher: turn a passing build worktree into a verified commit and a PR against ``main``.

The commit is created through the GitHub API (``createCommitOnBranch``) with the
maintainer's existing ``gh`` login, so GitHub signs it and authors it as the noreply
identity; no key, passphrase or agent is needed on the host (spec 039 V3).

Spec: specs/039-self-correcting-build-executor/spec.md (FR-3909, FR-3910, FR-3912)
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess  # nosec B404
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from alos.swarm.build import baseline, leak
from alos.swarm.build.risk import HOLD_LABEL, LOOP_LABEL, RiskResult

MERGE_CAP = 3
BASE_BRANCH = "main"
KINDS = ("fix", "feat")
SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_UNAVAILABLE = re.compile(
    r"error connecting|could not resolve|timeout|timed out|HTTP 401|bad credentials|"
    r"gh auth login|authentication|HTTP 5\d\d",
    re.I,
)
CREATE_COMMIT = """
mutation($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { oid url } }
}
""".strip()


class GitHubError(RuntimeError):
    """GitHub answered and refused the call."""


class GitHubUnavailable(GitHubError):
    """GitHub could not be reached or the login has expired; retry later."""


class GitHub(Protocol):
    """The two GitHub calls publishing needs; tests pass a fake."""

    def rest(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """Call a REST endpoint and return the parsed JSON."""

    def graphql(self, query: str, variables: dict[str, Any]) -> Any:
        """Run a GraphQL query and return its ``data``."""


class GhCli:
    """``GitHub`` over the ``gh api`` command with the maintainer's own login."""

    def __init__(self, timeout_s: float = 60.0) -> None:
        self.timeout_s = timeout_s

    def _call(self, args: list[str], body: dict[str, Any] | None) -> Any:
        gh_bin = shutil.which("gh")
        if gh_bin is None:
            raise GitHubUnavailable("gh is not installed")
        cmd = [gh_bin, "api", *args] + (["--input", "-"] if body is not None else [])
        try:
            # Fixed argument vector with the resolved gh binary; no shell.
            res = subprocess.run(  # noqa: S603  # nosec B603
                cmd,
                input=json.dumps(body) if body is not None else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitHubUnavailable(f"gh api timed out after {int(self.timeout_s)} s") from exc
        data = json.loads(res.stdout) if res.stdout.strip().startswith(("{", "[")) else None
        if isinstance(data, dict) and data.get("errors"):
            messages = "; ".join(str(e.get("message", e)) for e in data["errors"])
            raise GitHubError(messages)
        if res.returncode != 0:
            text = baseline.trim_output(res.stderr + res.stdout)
            raise (GitHubUnavailable if _UNAVAILABLE.search(text) else GitHubError)(text)
        return data if data is not None else {}

    def rest(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """Call a REST endpoint through ``gh api``."""
        return self._call(["--method", method, path], body)

    def graphql(self, query: str, variables: dict[str, Any]) -> Any:
        """Run a GraphQL query through ``gh api graphql``."""
        data = self._call(["graphql"], {"query": query, "variables": variables})
        return data.get("data", data) if isinstance(data, dict) else data


@dataclass
class Changes:
    """The staged files of a worktree, shaped for ``createCommitOnBranch``."""

    base: str
    additions: list[dict[str, str]] = field(default_factory=list)
    deletions: list[str] = field(default_factory=list)
    text: str = ""  # the staged diff of exactly these files, for the leak scan
    binary: list[str] = field(default_factory=list)


@dataclass
class PublishResult:
    """Status: opened, merge_cap, push_unavailable, publish_failed, leak or no_changes."""

    status: str
    reason: str = ""
    branch: str = ""
    pr_number: int | None = None
    url: str = ""
    commit: str = ""
    labels: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        """Plain dict for the job result."""
        return asdict(self)


def _staged_bytes(worktree: Path, path: str) -> bytes:
    """A file as git staged it, so line endings follow the repository's own settings."""
    git_bin = shutil.which("git")
    if git_bin is None:
        raise baseline.BuildError("git is not installed")
    # Fixed argument vector with the resolved git binary; no shell.
    res = subprocess.run(  # noqa: S603  # nosec B603
        [git_bin, "-C", str(worktree), "cat-file", "blob", f":{path}"],
        capture_output=True,
        timeout=60.0,
        check=False,
    )
    if res.returncode != 0:
        raise baseline.BuildError(f"git cat-file failed for {path}")
    return res.stdout


def changed_files(worktree: Path, paths: Sequence[str] = ()) -> Changes:
    """Files the worktree changed against its HEAD, as API file changes.

    With ``paths``, only those are read, so tool output left in the worktree by the test
    step never reaches the commit.
    """
    for args in (("add", "-A"), ("rev-parse", "HEAD")):
        code, out = baseline.git(worktree, *args)
        if code != 0:
            raise baseline.BuildError(f"git {args[0]} failed: {baseline.trim_output(out)}")
    changes = Changes(out.strip())
    literal = ("--literal-pathspecs",)
    selection = ("--cached", "--no-renames", "--", *paths)
    code, text = baseline.git(worktree, *literal, "diff", *selection)
    if code != 0:
        raise baseline.BuildError(f"git diff failed: {baseline.trim_output(text)}")
    changes.text = text
    code, out = baseline.git(worktree, *literal, "diff", "--name-status", "-z", *selection)
    if code != 0:
        raise baseline.BuildError(f"git diff failed: {baseline.trim_output(out)}")
    fields = out.split("\0")
    for status, path in zip(fields[0::2], fields[1::2], strict=False):
        if status.startswith("D"):
            changes.deletions.append(path)
        elif status:
            raw = _staged_bytes(worktree, path)
            if b"\0" in raw[:8000]:  # git's own binary test; the leak scan cannot read it
                changes.binary.append(path)
            changes.additions.append({"path": path, "contents": base64.b64encode(raw).decode()})
    return changes


def title_for(item: dict[str, Any]) -> tuple[str, str]:
    """Conventional Commits title and the branch kind (``fix`` unless the item says ``feat``)."""
    kind = str(item.get("kind", "fix"))
    kind = kind if kind in KINDS else "fix"
    text = " ".join(str(item.get("title") or item["id"]).split())
    return f"{kind}: {text}"[:72], kind


def pr_body(item: dict[str, Any], build: dict[str, Any], risk: RiskResult) -> str:
    """Evidence for the reviewer: attempts, baseline, triage and risk. No local paths."""
    attempts = build.get("attempts", [])
    trail = ", ".join(f"{a.get('number')}: {a.get('status')}" for a in attempts)
    held = "held with `do-not-merge`" if not risk.auto_merge_eligible else "eligible"
    lines = [
        f"<!-- alos-loop job: {item['id']} -->",
        "## Summary",
        f"Loop build for: {item.get('title') or item['id']}",
        f"Source: `{item.get('source_ref') or 'n/a'}`",
        "",
        "## Evidence",
        f"- Attempts: {len(attempts)} ({trail})",
        f"- Tests red before the change: {'yes' if build.get('baseline_red') else 'no'}",
        "- Baseline: apply, leak and test steps passed (host runner; sandbox is spec 039 PR-5)",
        f"- Triage: {build.get('triage', {}).get('label', 'n/a')}",
        f"- Risk tier: {risk.tier} ({', '.join(f'`{p}`' for p in risk.paths)})",
        f"- Auto Merge: {held}",
        "",
        "Spec: specs/039-self-correcting-build-executor/spec.md",
    ]
    return "\n".join(lines)


def _open_loop_prs(gh: GitHub, slug: str, max_pages: int = 20) -> int:
    """Open loop PRs against ``main``, counted over every page."""
    count = 0
    for page in range(1, max_pages + 1):
        query = f"state=open&base={BASE_BRANCH}&per_page=100&page={page}"
        prs = gh.rest("GET", f"repos/{slug}/pulls?{query}")
        count += sum(
            1 for pr in prs if LOOP_LABEL in {lb.get("name") for lb in pr.get("labels", [])}
        )
        if len(prs) < 100:
            break
    return count


def _create_branch(gh: GitHub, slug: str, branch: str, sha: str) -> None:
    """Create the loop branch at the base; never reset one that exists (a PR may use it)."""
    try:
        gh.rest("POST", f"repos/{slug}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
    except GitHubUnavailable:
        raise
    except GitHubError as exc:
        if "already exists" in str(exc):
            raise GitHubError(f"loop branch {branch} already exists; left untouched") from exc
        raise


def _commit_input(
    slug: str, branch: str, title: str, body: str, changes: Changes
) -> dict[str, Any]:
    return {
        "branch": {"repositoryNameWithOwner": slug, "branchName": branch},
        "expectedHeadOid": changes.base,
        "message": {"headline": title, "body": body},
        "fileChanges": {
            "additions": changes.additions,
            "deletions": [{"path": p} for p in changes.deletions],
        },
    }


def _refusal(
    repo_slug: str, text: str, changes: Changes, leak_terms: Sequence[str]
) -> tuple[str, str] | None:
    """``(status, reason)`` when nothing may be sent to GitHub, else ``None``."""
    if repo_slug.count("/") != 1:
        return "publish_failed", f"repo slug {repo_slug!r} is not owner/name"
    message = "\n".join(f"+{ln}" for ln in text.splitlines())
    findings = leak.scan_diff(message, leak_terms) + leak.scan_diff(changes.text, leak_terms)
    if findings:
        return "leak", leak.describe(findings)
    if changes.binary:
        return "leak", f"binary files cannot be leak-checked: {', '.join(changes.binary)}"
    if not (changes.additions or changes.deletions):
        return "no_changes", "the worktree has nothing to commit"
    return None


def _send(
    gh: GitHub, slug: str, title: str, body: str, changes: Changes, result: PublishResult, cap: int
) -> None:
    """Cap check, branch, API commit, PR and labels; fills ``result`` as it goes."""
    if _open_loop_prs(gh, slug) >= cap:
        result.status, result.reason = "merge_cap", f"{cap} loop PRs are already open"
        return
    _create_branch(gh, slug, result.branch, changes.base)
    commit = {"input": _commit_input(slug, result.branch, title, body, changes)}
    made = gh.graphql(CREATE_COMMIT, commit)
    result.commit = str(made["createCommitOnBranch"]["commit"]["oid"])
    held = HOLD_LABEL in result.labels
    pr_req = {"title": title, "head": result.branch, "base": BASE_BRANCH, "body": body}
    pr = gh.rest("POST", f"repos/{slug}/pulls", {**pr_req, "draft": held})
    result.pr_number, result.url = int(pr["number"]), str(pr.get("html_url", ""))
    try:
        gh.rest(
            "POST", f"repos/{slug}/issues/{pr['number']}/labels", {"labels": list(result.labels)}
        )
    except GitHubError:
        if held:  # a held PR without its hold label could auto-merge; never leave it open
            gh.rest("PATCH", f"repos/{slug}/pulls/{pr['number']}", {"state": "closed"})
        raise
    result.status, result.reason = "opened", f"PR #{result.pr_number} opened"


def publish(
    item: dict[str, Any],
    build: dict[str, Any],
    worktree: Path,
    gh: GitHub,
    repo_slug: str,
    risk: RiskResult,
    *,
    cap: int = MERGE_CAP,
    leak_terms: Sequence[str] = (),
) -> PublishResult:
    """Commit the worktree's changes through the API and open a labelled PR against ``main``."""
    title, kind = title_for(item)
    branch = f"{kind}/loop-{SAFE.sub('_', str(item['id'])).strip('_') or 'item'}"
    body = pr_body(item, build, risk)
    result = PublishResult("publish_failed", branch=branch, labels=risk.labels)
    changes = changed_files(worktree, risk.paths)
    refused = _refusal(repo_slug, f"{title}\n{body}", changes, leak_terms)
    if refused:
        result.status, result.reason = refused
        return result
    try:
        _send(gh, repo_slug, title, body, changes, result, cap)
    except GitHubUnavailable as exc:
        result.status, result.reason = "push_unavailable", str(exc)
    except GitHubError as exc:
        result.reason = str(exc)
    return result
