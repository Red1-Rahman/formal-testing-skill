# Pre-handoff quality gate

Run this before the final report, on everything you generated or adapted: scripts, tests,
workflow files, and any change to the covered source. The goal is that review finds design
questions, not lint, static-analysis or error-handling problems the project's own tools
would have caught.

Run the repository's own lint, tests, or other gates only if the user has said they trust the
repository. Otherwise ask first, or if unattended, do not run them and say so in the report.

## 1. Find the repository's own gates

Look for them before writing code. Run them on every file you added or changed only if the
user has said they trust the repository. Otherwise ask first, or if unattended, do not run
them and say so in the report. Gates to look for:

- Lint and format: `pyproject.toml` (ruff, flake8, pylint, black), `.eslintrc`, `rustfmt.toml`,
  `.pre-commit-config.yaml`, `Makefile`, `tox.ini`, `noxfile.py`, `package.json` scripts.
- Types: mypy or pyright config, `tsc`, `cargo clippy`.
- Static analysis: a CodeQL workflow (`.github/workflows/codeql*.yml`, `.github/codeql/`), Semgrep,
  Bandit, SonarCloud settings.
- Tests: the existing unit, integration and e2e commands, and the CI matrix (operating systems,
  language versions) the project uses.

If a gate cannot run where you are (CodeQL often cannot), say so in the report and apply its
usual rules by hand (section 2).

## 2. Rules that static analysis usually enforces

- **No empty `except` or silently ignored errors.** Either handle the error, or restructure so
  the failure case cannot occur (for example check for an attribute with `getattr` instead of
  catching `AttributeError`). If suppression is truly intended, name the exception, use
  `contextlib.suppress` or add a comment that says why it is safe.
- **Fail closed.** Any read, traversal, subprocess or parse failure must stop the run with a
  nonzero exit and a message. An error must never turn into "no findings", "unchanged" or an
  empty list.
- **Type annotations** on every function, including return types.
- **No unsafe paths.** Paths that come from input or configuration are checked (repository-relative,
  no `..`, no symlink following unless intended) before they are read or written.
- **No regular expressions that can backtrack badly.** Avoid nested unbounded quantifiers and
  overlapping alternatives; try each new pattern on a long adversarial string.
- **No unused imports or variables, mutable default arguments, or shadowed built-ins.**
- **Least privilege** in workflows: `permissions: contents: read` unless more is needed.

## 3. Exercise the error paths

When the user has said they trust the repository, run each script you generated or adapted
against hostile and broken inputs and confirm a nonzero exit with a clear message, never a
clean result. Otherwise ask first, or if unattended, do not run these checks and say so in the
report. Inputs to exercise:

- an unreadable file and an unreadable directory;
- a missing path and an empty directory (zero files must not report success);
- a symlink pointing outside the tree;
- a failing subprocess and a timed-out subprocess (simulate them in a test);
- malformed, truncated and empty input; paths with spaces and non-ASCII characters.

Add each of these as an automated test. Show the tests failing against the unfixed behavior
at least once, so you know they can fail.

## 4. Match the repository's CI conventions

Read the existing workflows first, then make the new one agree with them:

- permissions, `persist-credentials: false`, and how actions are pinned (full commit SHA or tag);
- triggers, path filters, concurrency, runner operating systems and timeouts;
- do not repeat jobs that already exist (unit tests, lint); the new workflow runs only the
  proof steps.

`references/ci-integration.md` has both an add-a-job pattern and a standalone template.

## 5. Run everything and report what ran

Run the repository's checks plus your new tests only if the user has said they trust the
repository. Otherwise ask first, or if unattended, do not run them and say so in the report.
When checks run, list in the report what ran and passed, what you could not run, and why. Do
not describe a gate as passed if you only reasoned about it.