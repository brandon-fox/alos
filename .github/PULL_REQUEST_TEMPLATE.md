## Summary & Rationale
<!-- What changed and why, for ONE concern. CI warns above 300 non-lockfile lines and fails above 600 (GIT_WORKFLOW.md § PR Size). Bigger work ships as a stack. -->

## Governance & Traceability
<!-- pr-governance fails while any line below still says TODO. -->
- **SpecKit Feature**: TODO `specs/NNN-feature-name/` (add the FR-XXX ids) or `N/A` for docs/chore/deps
- **Issue**: TODO `#123` or `N/A`
- **Stack Parent**: TODO `#123` (the PR this one builds on) or `none`
- **ADR Reference**: `docs/adr/NNNN-*.md` *(or `N/A`)*
- **Risk Tier**: `LOW` | `MEDIUM` | `HIGH`
- **Breaking Change**: `No` | `Yes (describe migration)`

## Pre-Merge Verification Checklist
- [ ] Commits are SSH/GPG signed (`git log -n 1 --show-signature`) and branch uses an allowed prefix per [GIT_WORKFLOW.md § Branch Naming](https://github.com/brandon-fox/alos/blob/main/GIT_WORKFLOW.md#branch-naming) (`feat/`, `fix/`, `docs/`, ...; never `claude/`)
- [ ] Unit, meta, and `@mocked` + `@live` BDD scenarios added/updated (`>= 90%` branch coverage)
- [ ] `ruff check`, `mypy`, `bandit`, `mkdocs build --strict`, and `pyadr check-adr-repo` pass cleanly with zero unjustified suppressions
