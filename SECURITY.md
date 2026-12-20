# Security notes

This repository ships instructions for coding agents plus a few small Python scripts. This
page says exactly what the scripts can do, so you can review them quickly.

## What the scripts execute

| Script | External programs | Network | Writes |
|---|---|---|---|
| `audit_proofs.py` | none | none | only the file named by `--emit-axiom-check` |
| `check_sync.py` | `git`, read-only subcommands only (`rev-parse`, `cat-file`, `diff`, `status`) | none | `verification/coverage.json`, only with `--mark-synced` |
| `validate_coverage.py` | none | none | none |

None of them run a shell, evaluate dynamic code, import modules by name at runtime or download anything.

## How `check_sync.py` limits its use of `subprocess`

`check_sync.py` has to ask git what changed, so it is the one script that starts a process.
It is hardened as follows:

- git is found with `shutil.which` and called with an argument list, never through a shell.
- Only the four read-only subcommands above are allowed. Anything else raises an error
  before a process starts.
- `--literal-pathspecs` is set, so a path such as `:(top)src` is treated as a plain name.
- Every call has a 60 second timeout and runs with `GIT_TERMINAL_PROMPT=0`.
- `coverage.json` is treated as untrusted input. `synced_commit` must be `UNSYNCED` or a hex
  hash (so it cannot be read by git as an option such as `--output=file`). Every path must
  be repository-relative with no `..`, no drive letter and no leading slash.
- `--mark-synced` writes the file atomically (temporary file in the same directory, then
  rename) and refuses when covered files or the proof have uncommitted changes.

Static scanners flag any use of `subprocess`. That finding is expected for this script and
is mitigated as described. Tests in `tests/test_check_sync.py` cover the hostile-input cases.

## What this repository's documentation tells agents to do

- Install only pinned tool versions, and only with the user's approval.
- Never pipe a download into a shell.
- Pin GitHub Actions to full commit SHAs.

## Reporting a problem

Open an issue on the repository, or contact the author through the profile linked in
`README.md`.
