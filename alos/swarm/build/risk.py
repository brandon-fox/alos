"""Risk classifier: the paths a diff touches decide how much evidence a merge needs.

LOW merges on the baseline alone. HIGH needs the HIGH checks (workflow audit, pinned
actions, lock check, dependency review, cross-family reviewer); until those exist a HIGH
PR is held with ``do-not-merge``. PROTECTED paths define the gate itself, so a PR that
touches one always waits for the maintainer. A path no list names is HIGH: unknown
territory fails closed.

The path lists live in ``alos/templates/build/risk.json``, which is itself PROTECTED.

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
_HEADER = re.compile(r"^(?:---|\+\+\+) (?:[ab]/)?(\S+)")
_GIT_LINE = re.compile(r"^diff --git a/(\S+) b/(\S+)")


@dataclass(frozen=True)
class RiskConfig:
    protected: tuple[str, ...]
    high: tuple[str, ...]
    low: tuple[str, ...]


@dataclass(frozen=True)
class RiskResult:
    tier: str
    paths: tuple[str, ...]
    by_tier: dict[str, tuple[str, ...]] = field(default_factory=dict)
    labels: tuple[str, ...] = (LOOP_LABEL,)

    @property
    def auto_merge_eligible(self) -> bool:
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


def touched_paths(diff: str) -> list[str]:
    """Every repository path a unified or git diff names, old and new side, in order."""
    seen: dict[str, None] = {}
    for line in diff.splitlines():
        match = _GIT_LINE.match(line)
        names = list(match.groups()) if match else []
        header = _HEADER.match(line)
        if header:
            names.append(header.group(1))
        for name in names:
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
