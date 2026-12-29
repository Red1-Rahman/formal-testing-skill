# CI integration

Goal: proofs run automatically next to the existing unit, integration and e2e tests,
without slowing the pipeline or duplicating work across operating systems.

## Principles

1. **Ubuntu only for proofs.** A proof is platform-independent mathematics; the model has no
   OS. Running it on macOS or Windows adds minutes (Windows runners are slowest) and zero
   assurance. Platform-specific facts (endianness, pointer width, path rules) are recorded as
   assumptions, and the normal cross-platform test matrix keeps checking the real code.
2. **Separate job, parallel to tests.** A failing proof should be visible on its own and not
   block fast feedback from unit tests.
3. **Path-filter.** Run when `verification/**` or the verified source changes, plus a
   scheduled full run.
4. **Cache the toolchain.** Lean, Kani and Dafny downloads dominate runtime.
5. **Fail on escape hatches, authoritatively.** Run `audit_proofs.py` for the fast static
   scan, and for Lean also verify the `#print axioms` report from the build log (below). The
   static scan is a first filter; the axiom report is the check that cannot be talked around.
6. **Tier the cost.** Tier 0 property tests in the normal test jobs; Tier 1/2 on PRs; slow
   Tier 3 nightly (`schedule`) and on changes to its files.
7. **Supply chain hygiene.** Pin every action to a full commit SHA and every tool to an exact
   version. Never pipe a download into a shell, and never install an unpinned tool. The
   examples below follow this; refresh the SHAs deliberately, not automatically.

## Two patterns

- **Pattern A: add a job** to the project's existing workflow. Choose it when the existing
  triggers and path filters already suit proofs and the team wants one workflow.
- **Pattern B: standalone workflow** (`.github/workflows/formal-verification.yml`). Choose it
  when proofs need different triggers (path filters, a nightly run), when you want a separate
  least-privilege `permissions` block, when slow proofs should not delay unrelated pull
  requests, or when CI is owned by someone else.

In both, run only the proof steps. Do not copy the project's unit, integration or lint jobs
into the proof workflow; they already run elsewhere.

## Pattern A: add a job to an existing workflow

Action SHAs below were current when this file was written. Keep the version comment next to
each SHA so reviewers can see what is pinned, and update them in a dedicated PR.

```yaml
  verify:
    name: formal testing
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          fetch-depth: 0   # check_sync.py needs history to compare against synced commits
          persist-credentials: false

      # --- Lean 4: installs the pinned toolchain, caches it, runs `lake build` --------
      - uses: leanprover/lean-action@ba3fdfe5c4476c925da13bf11a005ddb47e47aee  # v1.7.1
        with:
          lake-package-directory: verification/lean

      # --- Lean axiom check: the authoritative escape-hatch test -----------------------
      # Lake replays `#print axioms` output from cache, so this step is cheap and always
      # produces the report. The log is a repository-relative file, so a developer can run
      # exactly the same commands locally (see "Local commands").
      - name: Capture build log
        shell: bash
        working-directory: verification/lean
        run: lake build 2>&1 | tee ../../build.log

      # --- Static scan (any prover) plus the axiom report ------------------------------
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0  # v7.1.0
        with:
          python-version: "3.12"
      - name: Audit proofs (static scan and Lean axioms)
        run: >
          python .agents/skills/formal-testing/scripts/audit_proofs.py
          --check-axiom-log build.log verification/

      # --- Staleness check: covered code changed since the proof was confirmed ---------
      - name: Check proofs are in sync with code
        run: python .agents/skills/formal-testing/scripts/check_sync.py --warn-only
        # drop --warn-only once the team trusts it, so stale proofs block merges
```

Keep `Verification/AxiomCheck.lean` current by regenerating it whenever theorems are added:

```
python .agents/skills/formal-testing/scripts/audit_proofs.py \
  --emit-axiom-check verification/lean/Verification/AxiomCheck.lean verification/lean
```

The audit fails if a theorem is missing from the build log, so a stale `AxiomCheck.lean`
cannot hide a new proof. The root module must `import Verification.AxiomCheck` (the shipped
template already does).

`lean-action` also offers an optional `axiom-audit: true` input that runs a community tool
over the whole project. It is a good extra layer, but it needs a recent Lean and is separate
from the check above, so keep both if you can.

If you cannot use `lean-action`, install the Lean toolchain manager (elan) from a pinned
release of its official repository, verify the release checksum before running anything,
and run `elan` with a pinned `lean-toolchain`. See the elan documentation for the current
steps. Do not run an install script straight from a branch URL.

### Path filter, so the job only runs when relevant

```yaml
on:
  push:
  pull_request:
  schedule:
    - cron: "0 3 * * *"     # nightly full run
```
Prefer job-level conditions over workflow-level `paths:` if the other jobs must always run.
A simple pattern is a `changes` job that diffs against the base branch, then
`if: needs.changes.outputs.verification == 'true' || github.event_name == 'schedule'`.

### Other tools (drop-in steps)

Pin versions the same way. Replace the `<...>` placeholders with exact versions you have
tested locally.

```yaml
      # Kani (Rust, real code)
      - uses: model-checking/kani-github-action@ce6989a70f36d8353598fe0d6a2d24bff8ea0758  # v0.14.0
        with:
          working-directory: .
      # CBMC: install an exact version, then run it
      - run: sudo apt-get install -y cbmc=<exact-version>
      - run: cbmc src/buf.c --bounds-check --pointer-check --unwind 20
      # Dafny: exact version
      - run: dotnet tool install --global dafny --version <exact-version>
      - run: dafny verify verification/dafny/*.dfy
      # Property tests are just part of your normal test commands (pytest, cargo test, vitest).
```

## Pattern B: standalone workflow

Save as `.github/workflows/formal-verification.yml`. Adjust the `paths` to the files listed in
`coverage.json` (`covers` and `artifact`). Keep the workflow's own path in the list, so changes
to it are tested too. Action SHAs are the same as in Pattern A: refresh them deliberately.

```yaml
name: formal verification

on:
  push:
    branches: [main]
    paths:
      - "verification/**"
      - "src/**"                     # replace with the paths your proofs cover
      - ".github/workflows/formal-verification.yml"
  pull_request:
    paths:
      - "verification/**"
      - "src/**"                     # replace with the paths your proofs cover
      - ".github/workflows/formal-verification.yml"
  schedule:
    - cron: "0 3 * * *"              # nightly full run, also covers changes the filters miss
  workflow_dispatch:

permissions:
  contents: read                     # nothing else is needed

concurrency:
  group: formal-verification-${{ github.ref }}
  cancel-in-progress: true

jobs:
  verify:
    name: formal verification
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          fetch-depth: 0             # check_sync.py compares against earlier commits
          persist-credentials: false # the job never pushes

      - uses: leanprover/lean-action@ba3fdfe5c4476c925da13bf11a005ddb47e47aee  # v1.7.1
        with:
          lake-package-directory: verification/lean

      - name: Capture build log
        shell: bash
        working-directory: verification/lean
        run: lake build 2>&1 | tee ../../build.log

      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0  # v7.1.0
        with:
          python-version: "3.12"

      - name: Audit proofs (static scan and Lean axioms)
        run: >
          python .agents/skills/formal-testing/scripts/audit_proofs.py
          --check-axiom-log build.log verification/

      - name: Check proofs are in sync with code
        run: python .agents/skills/formal-testing/scripts/check_sync.py --warn-only
        # drop --warn-only once the team trusts it, so stale proofs block merges
```

Points to check when you adapt it:

- **Required status checks and `paths`.** A workflow skipped by a path filter reports no status,
  so a branch rule that requires this check will wait forever on pull requests that do not touch
  those paths. If the check is required, drop the `paths` filters (the job is fast once the
  toolchain is cached) or use a small `changes` job that always runs.
- **Match the repository.** If its other workflows pin actions to tags, or use different
  permissions or runners, follow them (see `references/handoff-checklist.md`).
- **Do not duplicate** existing test, lint or CodeQL jobs here.
- **Other provers.** Replace the Lean steps with the tool's steps from "Other tools"; keep the
  checkout options, permissions and concurrency block.

## Local commands (Windows, macOS, Linux)

These are the same commands the workflows run. They use only repository-relative files, never
CI-only variables such as `$RUNNER_TEMP`, so anyone can reproduce a CI result locally.

```
cd verification/lean && lake build 2>&1 | tee ../../build.log
python .agents/skills/formal-testing/scripts/audit_proofs.py --check-axiom-log build.log verification/
python .agents/skills/formal-testing/scripts/check_sync.py
```

Proofs run on Ubuntu in CI, so a green local `lake build` on any OS plus a green Ubuntu job
is the whole check; no extra OS matrix is needed. If the prover is not installed locally,
rely on the CI verify job rather than installing tools without the user's approval.

## Making failures useful

- Fail with the theorem name and file (Lean already prints it).
- When a proof breaks after a code change, treat it as a finding: either the code regressed
  or the model/spec is stale. Update both the model and the ledger row together.
- Add a counterexample found by a prover (Kani, Dafny, CBMC print them) as a regular unit
  test (for example under `tests/unit/`) so the bug stays dead on every OS.