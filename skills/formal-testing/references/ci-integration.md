# CI integration

Goal: proofs run automatically next to the existing unit, integration and e2e tests,
without slowing the pipeline or duplicating work across operating systems.

## Principles

1. **Ubuntu only for proofs.** A proof is platform-independent mathematics; the model has no
   OS. Running it on macOS/Windows adds minutes (Windows runners are slowest) and zero
   assurance. Platform-specific facts (endianness, pointer width, path rules) are recorded as
   assumptions, and the normal cross-platform test matrix keeps checking the real code.
2. **Separate job, parallel to tests.** A failing proof should be visible on its own and not
   block fast feedback from unit tests.
3. **Path-filter.** Run when `verification/**` or the verified source changes, plus a
   scheduled full run.
4. **Cache the toolchain.** Lean, Kani and Dafny downloads dominate runtime.
5. **Fail on escape hatches.** Always run `audit_proofs.py` so `sorry`/`axiom` cannot slip in.
6. **Tier the cost.** Tier 0 property tests in the normal test jobs; Tier 1/2 on PRs; slow
   Tier 3 nightly (`schedule`) and on changes to its files.

## GitHub Actions: add a job to `.github/workflows/ci.yml`

```yaml
  verify:
    name: formal testing
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # check_sync.py needs history to compare against synced commits

      # --- Lean 4 -------------------------------------------------------
      - name: Install elan (Lean toolchain manager)
        run: |
          curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh -s -- -y --default-toolchain none
          echo "$HOME/.elan/bin" >> "$GITHUB_PATH"

      - name: Cache Lean toolchain and build
        uses: actions/cache@v4
        with:
          path: |
            ~/.elan
            verification/lean/.lake
          key: lean-${{ runner.os }}-${{ hashFiles('verification/lean/lean-toolchain', 'verification/lean/lake-manifest.json') }}

      - name: Check proofs
        working-directory: verification/lean
        run: lake build

      # --- Escape-hatch audit (any prover) ------------------------------
      - uses: actions/setup-python@v5
        with:
          python-version: "3.x"
      - name: Audit proofs for sorry/axiom/admit
        run: python .agents/skills/formal-testing/scripts/audit_proofs.py verification/

      # --- Staleness check: covered code changed since the proof was confirmed ---
      - name: Check proofs are in sync with code
        run: python .agents/skills/formal-testing/scripts/check_sync.py --warn-only
        # drop --warn-only once the team trusts it, so stale proofs block merges
```

Pin third-party actions to a commit SHA if the repo's policy requires it. A community
action (`leanprover/lean-action`) can replace the elan, cache and build steps; check its
current docs.

### Path filter, so the job only runs when relevant

```yaml
on:
  push:
  pull_request:
  schedule:
    - cron: "0 3 * * *"     # nightly full run
```
Prefer job-level conditions over workflow-level `paths:` if the other jobs must always run.
A simple pattern is a `changes` job using `dorny/paths-filter`, then
`if: needs.changes.outputs.verification == 'true' || github.event_name == 'schedule'`.

### Other tools (drop-in steps)

```yaml
      # Kani (Rust, real code)
      - uses: model-checking/kani-github-action@v1     # then: cargo kani
      # CBMC
      - run: sudo apt-get install -y cbmc && cbmc src/buf.c --bounds-check --pointer-check --unwind 20
      # Dafny
      - run: dotnet tool install --global dafny && dafny verify verification/dafny/*.dfy
      # Property tests are just part of your normal test commands (pytest, cargo test, vitest).
```

## Local commands (Windows, macOS, Linux)

```
cd verification/lean && lake build
python .agents/skills/formal-testing/scripts/audit_proofs.py verification/
python .agents/skills/formal-testing/scripts/check_sync.py
```
Because the user's primary workstation is Windows and CI proofs run on Ubuntu only, a green
local `lake build` on Windows plus a green Ubuntu job is the whole check; no
windows-latest wait is needed. If Lean is not installed locally, run the verify job in CI.

## Making failures useful

- Fail with the theorem name and file (Lean already prints it).
- When a proof breaks after a code change, treat it as a finding: either the code regressed
  or the model/spec is stale. Update both the model and the ledger row together.
- Add a counterexample found by a prover (Kani, Dafny, CBMC print them) as a regular unit
  test in `tests/unit/` so the bug stays dead on every OS.
