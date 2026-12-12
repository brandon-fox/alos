"""Risk classifier: the paths a diff touches decide how much evidence a merge needs.

LOW merges on the baseline alone; HIGH is held with ``do-not-merge`` until the HIGH checks
exist; PROTECTED always waits for the maintainer. A path no list names is HIGH. The lists
live in ``alos/templates/build/risk.json``, which is itself PROTECTED.

Spec: specs/039-self-correcting-build-executor/spec.md (FR-3908, User Story 3)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[2] / "templates" / "build" / "risk.json"
TIERS = ("PROTECTED", "HIGH", "LOW")
LOOP_LABEL = "alos-loop"
HOLD_LABEL = "do-not-merge"
_HEADER = re.compile(r"^(?:---|\+\+\+) (.+?)(?:\t.*)?$")
_RENAME = re.compile(r"^(?:rename|copy) (?:from|to) (.+)$")
_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_GIT_LINE = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


@dataclass(frozen=True)
class RiskConfig:
    """Path prefixes per tier, from ``risk.json``."""

    protected: tuple[str, ...]
    high: tuple[str, ...]
    low: tuple[str, ...]


@dataclass(frozen=True)
class RiskResult:
    """The tier of a diff, the paths in each tier, and the PR labels to apply."""

    tier: str
    paths: tuple[str, ...]
    by_tier: dict[str, tuple[str, ...]] = field(default_factory=dict)
    labels: tuple[str, ...] = (LOOP_LABEL,)

    @property
    def auto_merge_eligible(self) -> bool:
        """True when the PR carries no hold label."""
        return HOLD_LABEL not in self.labels

    @property
    def escalate(self) -> bool:
        """PROTECTED items go to the escalation list as well as opening a held PR."""
        return self.tier == "PROTECTED"


def load_config(path: Path = CONFIG_PATH) -> RiskConfig:
    """Read the path lists; each tier must be a list of path prefixes."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    lists: dict[str, tuple[str, ...]] = {}
    for key in ("protected", "high", "low"):
        value = raw.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"risk config {key!r} must be a list of path prefixes")
        lists[key] = tuple(value)
    return RiskConfig(lists["protected"], lists["high"], lists["low"])


def _unquote(name: str) -> str:
    r"""Undo git's C-style quoting of unusual filenames (``"a\303\251.md"``)."""
    if not (len(name) >= 2 and name[0] == name[-1] == '"'):
        return name
    out, raw, i = bytearray(), name[1:-1], 0
    while i < len(raw):
        if raw[i] == "\\" and i + 3 < len(raw) and raw[i + 1 : i + 4].isdigit():
            out.append(int(raw[i + 1 : i + 4], 8))
            i += 4
        elif raw[i] == "\\" and i + 1 < len(raw):
            out.extend(_ESCAPES.get(raw[i + 1], raw[i + 1]).encode())
            i += 2
        else:
            out.extend(raw[i].encode())
            i += 1
    return out.decode("utf-8", errors="replace")


def _strip_side(name: str) -> str:
    return name[2:] if name[:2] in ("a/", "b/") else name


def _names(line: str) -> list[str]:
    header = _HEADER.match(line)
    if header:
        return [_strip_side(_unquote(header.group(1)))]
    rename = _RENAME.match(line)
    if rename:
        return [_unquote(rename.group(1))]
    git_line = _GIT_LINE.match(line)
    return list(git_line.groups()) if git_line else []


def touched_paths(diff: str) -> list[str]:
    """Every repository path a unified or git diff names, old and new side, in order.

    File headers are read whole, so names with spaces or git's quoting survive.
    """
    seen: dict[str, None] = {}
    old = new = 0  # lines left in the current hunk; inside one nothing is a header
    for line in diff.splitlines():
        if old > 0 or new > 0:
            old -= line[:1] in (" ", "-")
            new -= line[:1] in (" ", "+")
            continue
        hunk = _HUNK.match(line)
        if hunk:
            old, new = (int(n) if n else 1 for n in hunk.groups())
        for name in [] if hunk else _names(line):
            if name != "/dev/null":
                seen.setdefault(name, None)
    return list(seen)


def tier_of(path: str, config: RiskConfig) -> str:
    """PROTECTED beats HIGH beats LOW; a path no list names is HIGH."""
    if any(path.startswith(p) for p in config.protected):
        return "PROTECTED"
    if any(path.startswith(p) for p in config.high):
        return "HIGH"
    if any(path.startswith(p) for p in config.low):
        return "LOW"
    return "HIGH"


def classify(diff: str, config: RiskConfig | None = None, *, auto_merge: bool = True) -> RiskResult:
    """Tier and PR labels for a diff. ``auto_merge=False`` holds even LOW PRs for a human."""
    cfg = config or load_config()
    paths = touched_paths(diff)
    grouped: dict[str, list[str]] = {t: [] for t in TIERS}
    for path in paths:
        grouped[tier_of(path, cfg)].append(path)
    tier = next((t for t in TIERS if grouped[t]), "HIGH")
    held = tier != "LOW" or not auto_merge
    labels = (LOOP_LABEL, HOLD_LABEL) if held else (LOOP_LABEL,)
    by_tier = {t: tuple(v) for t, v in grouped.items() if v}
    return RiskResult(tier, tuple(paths), by_tier, labels)
