# Changelog

## 1.2.1

Security
- Added a `Trust boundary` section to `SKILL.md` and aligned unattended guidance so
  repository content is treated as data and untrusted code is not built or run without the
  user's approval.
- Removed installer commands from `skills/formal-testing/README.md`. The root README now
  pins the installer to `skills@1.12.2` and release tag `v1.2.1`.
- Added `tools/skill_policy/` static policy checks, tests, and
  `.github/workflows/skill-policy.yml` to run the checker on pull requests, pushes to
  `main`, and workflow calls. Snyk Agent Scan runs manually on `workflow_dispatch` and is
  non-blocking.

## 1.2.0

- `audit_proofs.py`: `--emit-axiom-check` now writes only a `.lean` file inside a Lean
  project, never through a symlink, and never over a file it did not generate. Directory
  scans no longer follow symlinks. Input files must be regular files. `module_name` no longer
  crashes on a path outside the project.

## 1.1.0

Security
- `ci-integration.md`: removed the unpinned remote-script install of elan; Lean is installed through a pinned
  `leanprover/lean-action`, and all actions are pinned to full commit SHAs.
- `tool-selection.md`: every install command is pinned, and agents must ask the user before
  installing anything.
- `check_sync.py`: validates `synced_commit` (hex or `UNSYNCED`) and all paths, uses literal
  pathspecs, a read-only git allow-list and a timeout, and writes atomically. See
  `SECURITY.md`.

Correctness
- `audit_proofs.py`: replaced line-based comment stripping with a lexer (nested block
  comments, strings, raw strings, char literals). Unterminated comments and strings are
  reported instead of hiding the rest of the file.
- `audit_proofs.py`: `axiom` is detected after attributes and modifiers. Added `opaque`,
  `partial`, `decide +native`, `skipKernelTC`, `ofReduceBool`, more Coq, Dafny and Verus
  rules. `kani::assume(cond)` preconditions are no longer flagged.
- New Lean axiom check: `--emit-axiom-check` generates `AxiomCheck.lean` and
  `--check-axiom-log` verifies the `#print axioms` report from the build log.
- `check_sync.py`: resolves paths from the repository root, handles renames, checks that the
  proof artifact exists, and reports `REVIEW` (or fails with `--strict-artifacts`) when it
  changed since the synced commit.

Other
- Removed workstation-specific wording from the skill and references.
- Added optional `scripts/validate_coverage.py` (Pydantic) and a unit test suite.
- Template: added generated `Verification/AxiomCheck.lean`.