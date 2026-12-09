"""Pre-commit hygiene gate blocking workstation paths, hostnames, and non-allowlisted emails."""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence

SKIP_NAMES: frozenset[str] = frozenset(
    {"uv.lock", "Cargo.lock", "package-lock.json", "poetry.lock"}
)
ALLOWED_HOME_USERS: frozenset[str] = frozenset(
    {"runner", "app", "vscode", "nonroot", "alos", "ubuntu", "user", "node"}
)
ALLOWED_PLACEHOLDER_USERS: frozenset[str] = frozenset({"user", "<user>", "username"})
ALLOWED_EMAIL_EXACT: frozenset[str] = frozenset({"noreply@github.com", "noreply@anthropic.com"})
ALLOWED_DECORATOR_DOMAINS: frozenset[str] = frozenset(
    {"icontract.ensure", "icontract.require", "icontract.invariant"}
)
ALLOWED_EMAIL_SUFFIXES: tuple[str, ...] = (
    "@users.noreply.github.com",
    "@example.com",
    "@example.org",
    "@example.net",
)

RE_UNIX_USERS = re.compile(r"/Users/([A-Za-z0-9._<>-]+)")
RE_UNIX_HOME = re.compile(r"/home/([A-Za-z0-9._<>-]+)")
RE_WIN_USERS = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}([A-Za-z0-9._<>-]+)")
RE_WSL_MNT = re.compile(r"/mnt/[a-z]/")
RE_FILE_URI = re.compile(r"file:///")
RE_HOSTNAME = re.compile(r"(?i)\bfoxgaming\b|\b[a-z0-9-]+\.local\b")
RE_EMAIL = re.compile(r"(?<![A-Za-z0-9_.\\])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _tracked_files() -> list[str]:
    git_exe = shutil.which("git")
    if git_exe is None:
        return []
    raw = subprocess.check_output([git_exe, "ls-files", "-z"])  # noqa: S603
    return [entry.decode("utf-8", errors="replace") for entry in raw.split(b"\x00") if entry]


def _scan_line(rel: str, idx: int, line: str) -> list[str]:
    """Return hygiene violation strings for a single text line."""
    if "hygiene: allow" in line:
        return []

    findings: list[str] = []
    for label, pattern, allowed in (
        ("macOS/Unix user path", RE_UNIX_USERS, ALLOWED_PLACEHOLDER_USERS),
        ("workstation /home path", RE_UNIX_HOME, ALLOWED_HOME_USERS),
        ("Windows user path", RE_WIN_USERS, ALLOWED_PLACEHOLDER_USERS),
    ):
        for match in pattern.finditer(line):
            if match.group(1).lower() not in allowed:
                findings.append(f"{rel}:{idx}: {label} '{match.group(0)}'")

    for label, pattern in (
        ("WSL mount path", RE_WSL_MNT),
        ("local file:/// URI", RE_FILE_URI),
        ("local/workstation hostname", RE_HOSTNAME),
    ):
        if pattern.search(line):
            findings.append(f"{rel}:{idx}: {label}")

    for match in RE_EMAIL.finditer(line):
        email = match.group(0).lower()
        domain = email.partition("@")[2]
        if (
            email in ALLOWED_EMAIL_EXACT
            or email.endswith(ALLOWED_EMAIL_SUFFIXES)
            or domain in ALLOWED_DECORATOR_DOMAINS
        ):
            continue
        findings.append(f"{rel}:{idx}: non-allowlisted email '{email}'")
    return findings


def scan_file(path: pathlib.Path) -> list[str]:
    """Scan a single text file and return formatted violation lines."""
    rel = path.as_posix()
    if path.name in SKIP_NAMES or rel.endswith("scripts/check_hygiene.py") or not path.is_file():
        return []

    data = path.read_bytes()
    if b"\x00" in data:
        return []

    findings: list[str] = []
    for idx, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), start=1):
        findings.extend(_scan_line(rel, idx, line))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    """Scan passed file arguments or all git-tracked files."""
    args = list(sys.argv[1:] if argv is None else argv)
    targets = args if args else _tracked_files()
    violations: list[str] = []
    for target in targets:
        violations.extend(scan_file(pathlib.Path(target)))

    if violations:
        print("Hygiene gate failed with violations:", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
