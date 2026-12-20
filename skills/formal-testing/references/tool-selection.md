# Choosing a tool

Always start from the language of the code, then pick the lowest tier that delivers a
guarantee the user cares about. Verify the tool exists (`<tool> --version`) before
recommending it, and check current docs, because this field moves fast and versions change.

## Table of contents
1. By language
2. Tool notes
3. Installing
4. Choosing between tiers

## 1. By language

| Language | Tier 0 (random) | Tier 1 (bounded proof) | Tier 2 (real-code proof) | Tier 3 (model / extraction) |
|---|---|---|---|---|
| Rust | proptest, cargo-fuzz | Kani | Verus, Prusti, Creusot | Lean 4 via Aeneas or hax; Lean model by hand |
| C / C++ | libFuzzer, AFL++ | CBMC, ESBMC | Frama-C (WP), VST on Rocq | Rocq/Isabelle/Lean model |
| Python | Hypothesis | CrossHair (symbolic) | Nagini (limited), or Dafny port | Lean 4 or Dafny model of the algorithm |
| TypeScript / JS | fast-check | (limited) | Dafny core compiled to a JS target | Lean 4 or Dafny model of the algorithm |
| Java / Kotlin | jqwik, Jazzer | JBMC | OpenJML, KeY | Isabelle/Lean model |
| Go | native fuzzing, rapid | (limited) | Gobra | Lean/Dafny model |
| Haskell | QuickCheck | (n/a) | Liquid Haskell | Rocq/Lean |
| Smart contracts | Echidna, Foundry fuzz | Halmos, Certora (commercial) | Certora, K framework | Lean/Rocq models |
| Protocols / concurrency | (n/a) | TLC (TLA+), Alloy | TLA+ with TLAPS, P | Lean/Isabelle |

Dafny is the pragmatic "write it once, verify, compile" option: it verifies programs
automatically with an SMT solver and compiles to several targets (check current docs for
the list, which has included C#, Java, Go, JavaScript and Python). Use it when the user is
willing to write the verified core in Dafny and call it from the host language.

## 2. Tool notes

- **Property-based testing / fuzzing**: not proof, but finds most bugs cheaply. Always do
  this tier even when you go higher, it validates the spec by running it.
- **Kani (Rust)**: bounded model checking on real Rust. Write `#[kani::proof]` harness with
  `kani::any()` inputs and `kani::assume` preconditions. Complete up to loop-unwind and size
  bounds, so say the bound. Excellent for memory safety and overflow.
- **CBMC / ESBMC (C/C++)**: same idea for C. Good for bounds, pointer and overflow checks.
- **CrossHair (Python)**: symbolic execution against contracts or type hints; finds
  counterexamples, proves little. Pair with Hypothesis.
- **Verus (Rust)**: SMT-based verification of real Rust with `requires`/`ensures`; scales to
  systems code, steeper annotation burden than Kani.
- **Dafny**: contracts + loop invariants + decreases; SMT automation; widely taught.
- **Frama-C/WP (C)**: ACSL annotations, SMT discharge, mature in safety-critical industry.
- **Lean 4**: dependent-type proof assistant plus a real programming language. Most flexible,
  most manual. Strong automation via `omega`, `simp`, `decide`, `grind`, and Mathlib for
  maths-heavy proofs. Excellent for modelled algorithms, data structures, protocol logic.
- **Rocq (Coq) / Isabelle**: comparable power; choose them when the project already uses
  them (e.g. CompCert, seL4 ecosystems).
- **TLA+ / Alloy**: for designs (protocols, concurrency, distributed systems), not code.

## 3. Installing (typical)

**Ask before installing anything.** Installing a tool runs third-party code on the user's
machine. Show the exact pinned command first, wait for approval, and never install an
unpinned or unverified tool. In a sandbox without approval or network access, write the spec
and artifacts, and give the user the commands to run themselves (see the last paragraph).

Typical sources. Always choose an exact version and pin it (`<x.y.z>` below stands for the
version you have tested):

- Lean 4: the elan toolchain manager from the official repository (https://github.com/leanprover/elan),
  taken from a release asset with its checksum verified, or from a system package. The
  project's `lean-toolchain` file then pins the compiler, and `lake build` fetches exactly
  that version.
- Kani: the `kani-verifier` crate from crates.io at version `<x.y.z>` (use the locked
  dependency set), followed by Kani's own one-time setup step.
- Dafny: the `dafny` .NET global tool at version `<x.y.z>`, or the release zip from the Dafny
  GitHub releases (it bundles the Z3 it needs).
- CBMC: your system package manager at an exact package version, or a release binary with its
  checksum checked.
- Hypothesis / fast-check / proptest: the project's normal package manager, recorded in its
  existing lock file.
- CrossHair: the `crosshair-tool` package from PyPI at version `<x.y.z>`, preferably in a
  virtual environment.

Record the exact tool versions in the trust ledger so the result can be reproduced.

If the sandbox has no network or no install rights, or the user has not approved an install,
say so, write the spec and artifacts, and give the user the run commands.

## 4. Choosing between tiers

Ask: what failure would be unacceptable, and what size is the code?
- Memory safety or overflow in small Rust/C: Kani/CBMC gives a fast real-code answer.
- Full functional correctness of a small core: Verus/Dafny/Frama-C, or Lean model.
- An algorithm that must hold for unbounded inputs and the user wants Lean: model it,
  prove it, then test the real code against the model with Tier 0 (differential testing).
- Python/TS projects: verify the algorithmic core as a Lean or Dafny model, keep Hypothesis /
  fast-check running the real code against the same properties.