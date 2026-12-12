# ALOS Git Workflow & Governance Guide

This document establishes the mandatory Git workflow, branch governance, commit signing, and code quality standards for the ALOS project.

---

## 1. Branching Strategy (Trunk-Based Development)

- **Primary Branch**: `main`
  - `main` is the single source of truth for production-ready code.
  - Commits directly to `main` are restricted. All changes must be delivered via dedicated feature/chore/fix branches and submitted via Pull Requests.

<a id="branch-naming"></a>
- **Branch Naming (owning statement; every other doc points here)**:
  - The source of truth is the `Enforce branch naming strategy` step of the `pr-governance` job in `.github/workflows/quality-gate.yml`. A PR whose head branch fails it cannot merge.
  - Allowed: `feat/`, `fix/`, `chore/`, `docs/`, `ci/`, `refactor/`, `test/`, `build/`, `perf/`, `release/`, `hotfix/`, `stack/` followed by `[A-Za-z0-9._/-]+`, or a SpecKit branch `NNN-<slug>` (exactly three digits, lowercase slug, e.g. `040-local-model-brain`). `dependabot/`, `autofix/` and `brand/` are reserved for bots and automation.
  - Common choices: `feat/<short-description>` for new capabilities (e.g. `feat/context-rag`), `fix/<issue-description>` for bug fixes, `chore/<task-name>` for tooling and dependencies, `docs/<doc-name>` for documentation and spec-only changes.
  - **Agents**: a harness-assigned branch such as `claude/<session-slug>` (or any other prefix not listed above) is rejected. Rename it before the first push: `git branch -m feat/<slug>` (or `fix/`, `docs/`, ...), then `git push -u origin feat/<slug>`. If it was already pushed, push the renamed branch, open the PR from it, and close the PR from the old branch.
  - SpecKit's `create-new-feature.ps1 -Timestamp` produces `YYYYMMDD-HHMMSS-<slug>`, which this rule rejects. Use the default sequential numbering.

---

## 2. Commit Signing Policy (Mandatory)

All commits in the ALOS codebase **MUST** have verified SSH or GPG signatures.

### SSH Signing Setup
1. Ensure your SSH key is added to Git configuration:
   ```bash
   git config --global gpg.format ssh
   git config --global user.signingkey ~/.ssh/id_ed25519.pub
   git config --global commit.gpgsign true
   ```
2. Verify commit signature:
   ```bash
   git log --show-signature -n 1
   ```

---

## 3. Git Isolation & Atomic Commits

To support concurrent AI agent operations and ensure atomic revision history:

- **STRICTLY FORBIDDEN**:
  - `git add .`
  - `git add -A`
  - `git commit -a`

- **MANDATORY**:
  - Explicitly stage ONLY the files modified for the specific task:
    ```bash
    git add alos/memory/spec_rag.py tests/test_spec_rag.py
    git commit -m "feat(rag): add spec-aware RAG indexer module"
    ```

---

## 4. Git Hygiene & Cache Prevention

- **Ignore Rules**:
  - Python byte-compiled artifacts (`**/__pycache__/`, `*.pyc`, `*.pycc`) MUST remain un-tracked.
  - Tooling cache folders (`.pytest_cache`, `.ruff_cache`, `.mypy_cache`) are strictly ignored in `.gitignore`.

- **Pre-Commit Verification**:
  - Always run `git status -s` and `git ls-files --others` before committing to verify zero unintended or cache files are staged.

---

## 5. Developer Tooling & Git Hooks

- **Pre-Commit Hooks** (`git commit`):
  - Trailing whitespace removal
  - YAML/JSON/TOML syntax checks
  - Private key & secret leak detection
  - `ruff` linting and formatting (`ruff check --fix`, `ruff format`)
  - `pytest-light-unit`: Fast unit, meta, AST, and SpecKit tests (`pytest -m "not docker" --ignore=tests/benchmarks`) on every commit
  - Sonar code quality scan verification

- **Pre-Push & Pre-Handback Validation Gates** (`git push` & `.\scripts\run-validation-suite.ps1`):
  - `bandit`: AST security vulnerability scan
  - `mypy`: Strict type check verification across `alos`, `tests`, and `features`
  - `pytest`: Full unit & integration test suite with `>= 85%` coverage enforcement
  - `behave`: Full BDD user scenario suite running **both `@mocked` and `@live` hardware/model integration calls** before any hand-back or manual stage
  - `pyadr check-adr-repo`: ADR repository sanity verification
  - `sonar-scanner`: Comprehensive Sonar code quality and bug / vulnerability gate audit

- **Automated AI Code Review (CodeRabbit)** (`Pull Request`):
  - Configured via [`.coderabbit.yaml`](.coderabbit.yaml).
  - Performs automated line-by-line code review, architecture check, SpecKit SDD compliance, and security audits.
  - Generates high-level summaries and Mermaid sequence diagrams.
  - Interactive Q&A and command triggers via `@coderabbitai` in PR comments. See [CodeRabbit Guide](docs/CODERABBIT_GUIDE.md).


---

## 6. Code Quality, Exception Documentation & Agent Directives

- **Fix-First Mindset**: AI agents and developers must ALWAYS prioritize fixing bugs, lint warnings, type errors, and Sonar code smells over ignoring or suppressing them (`# noqa`, `# type: ignore`, `NOSONAR`), even when fixing is significantly harder.
- **Rule Exception Documentation**: Every inline suppression (e.g. `# noqa: F401`, `# type: ignore`) MUST be accompanied by an explicit inline or preceding technical justification comment. Undocumented suppressions will fail pre-commit and pre-push validation.

---

## 6. Development Workflow Quickstart

```powershell
# 1. Initialize dev environment and git hooks
.\.specify\scripts\powershell\setup-dev-environment.ps1
.\.specify\scripts\powershell\setup-git-workflow.ps1

# 2. Create feature branch off main
git checkout main
git pull upstream main
git checkout -b feat/my-feature

# 3. Code, test, and run pre-commit checks manually
uv run ruff check alos tests
uv run ruff format alos tests
uv run mypy alos
uv run bandit -r alos
uv run pytest

# 4. Explicitly stage and sign commit
git add <explicit-files>
git commit -m "feat(scope): descriptive commit message"

# 5. Push branch and open PR
git push origin feat/my-feature
```

---

<a id="merge-flow"></a>
## 7. Merge Flow, Stacks & PR Size

Rules owned by `specs/038-enterprise-cicd-pipeline/` FR-014..FR-018.

### Merge flow
- A PR merges when `ci-merge-gate` is green and every review thread is resolved. Auto-merge squashes it.
- `main` does **not** require an up-to-date branch. Do not rebase or click "Update branch" because a PR is behind; rebase only to fix a conflict. Bot rebases are off unless the repository variable `ALOS_REBASE_QUEUE` is `true`.
- GitHub merge queue is not offered on user-owned repositories. `quality-gate.yml` keeps its `merge_group` trigger for a future move to an organization.
- Auto Merge needs the `PR_QUEUE_TOKEN` secret (fine-grained PAT: contents, pull requests, actions = write on this repo). Merges made with `GITHUB_TOKEN` start no push-to-`main` workflows; Auto Merge warns when the secret is missing.

### Review threads
- An unresolved thread blocks the merge with no failing check. After fixing what a thread asks, reply with the fixing commit and **resolve the thread** (PR UI, or the GraphQL `resolveReviewThread` mutation). If you disagree, reply why and leave it for Brandon.

### PR size and content
- One concern per PR. `pr-size` warns above 300 and fails above 600 changed lines (lockfiles excluded). Ruff fails any function above cyclomatic complexity 12.
- Fill the three traceability lines in `.github/PULL_REQUEST_TEMPLATE.md`: **SpecKit Feature** (with FR ids) or `N/A`, **Issue** `#N` or `N/A`, **Stack Parent** `#N` or `none`. `pr-governance` reads the live body, so fix the body and re-run failed jobs.
- Work over 600 lines ships as a stack, not as one PR.

<a id="stacks"></a>
### Stacks (work that depends on an unmerged PR)
- When a change needs code from an open PR, **stack it**: do not wait for the merge, do not add it to the parent PR, and do not copy the parent's changes onto a branch from `main`.
- Use GitHub's native stacked pull requests. Each layer is its own small PR whose base is the layer below; GitHub rebases the upper layers (signed) when the bottom merges, and CI runs on every layer.
- With the GitHub CLI: `gh extension install github/gh-stack`, then `gh stack init --base main`, `gh stack add <branch>` per layer, `gh stack submit --auto` to push and open the PRs, `gh stack sync` after a lower layer changes or merges.
- Without `gh stack` (cloud agents): branch each layer from the layer below, open each PR with `base` set to the parent's branch, and set **Stack Parent** to the parent PR. Brandon links them with `gh stack link <bottom-pr> <next-pr> ...`. After the parent merges, rebase the child onto `main` only if GitHub has not already done it.
- Every layer uses an allowed branch prefix. `stack/<topic>/<n>-<slug>` is available when no other prefix fits.
