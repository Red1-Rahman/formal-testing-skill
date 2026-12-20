# Lean 4 guide

Lean 4 is both a programming language and a proof assistant. Proofs are checked by a small
kernel, so if it compiles without `sorry`/custom axioms, the theorem holds *for the model
as written*.

## Table of contents
1. Project setup
2. Model-then-prove pattern
3. Faithful modelling rules
4. Tactic cheat sheet
5. Connecting to real code (Aeneas, hax, differential tests)
6. Common errors
7. Lean in CI

## 1. Project setup

Copy `assets/lean-template/` to `verification/lean/` in the project, then:

```
cd verification/lean
lake build          # checks every proof; exit code 0 means all theorems verified
```
`lean-toolchain` pins the Lean version (elan downloads it automatically). Add each new proof
file under `Verification/` and import it from `Verification.lean`, otherwise `lake build`
does not check it. Add dependencies (Mathlib) in `lakefile.toml` only when needed; Mathlib
makes builds much slower and needs caching (`lake exe cache get`).

## 2. Model-then-prove pattern

1. Write a pure, total Lean function mirroring the real one (`def`). Return `Option`/`Except`
   where the real code errors.
2. State theorems about it (`theorem`), one per English property from the spec.
3. Prove them. Start with the unfinished proof placeholder while exploring, but never commit
   it: the audit script rejects it.

Pattern for "for all lengths" statements: leave sizes as universally quantified `Nat`
variables. Because Lean quantifies over every natural number, one theorem covers lengths 4,
10, 50 and everything else. That is the leap from unit tests to proof.

```lean
theorem copyInto_length (dst src r : List UInt8) (off n : Nat)
    (h : copyInto dst src off n = some r) : r.length = dst.length := by ...
```

Use `List`/`Array`/`ByteArray`/`BitVec` for data; use `Nat` for sizes unless the point is
overflow, then use the real width (`UInt64`, `BitVec 64`).

## 3. Faithful modelling rules

- Mirror control flow and boundary behavior exactly, including error paths.
- Do not "improve" the model; if the code has a bug, the model should have it, and the proof
  should expose it.
- Comment the model with the source file and function it represents. Review when either changes.
- Represent mutation functionally (return a new list/array). Aliasing, concurrency and
  undefined behavior are outside a pure model: list them as assumptions.
- Use `UInt8/16/32/64` or `BitVec n` when wraparound matters; prove no-overflow explicitly.

## 4. Tactic cheat sheet

| Goal looks like | Try |
|---|---|
| linear arithmetic over Nat/Int (`a + b ≤ c`) | `omega` |
| rewrite and simplify | `simp`, `simp at h`, `simp_all` |
| split an `if`/`match` in the goal or hypothesis | `split`, `split at h`, `by_cases` |
| induct on a list / nat / structure | `induction xs with ...`, `cases` |
| decidable finite check | `decide` (small cases only) |
| unfold a definition | `unfold f`, `simp [f]` |
| bring hypothesis pieces into scope | `obtain ⟨h1, h2⟩ := h`, `rcases` |
| substitute an equality | `subst h` |
| rewrite with a known lemma | `rw [lemma]`, `rw [← lemma]` |
| search for a lemma | `exact?`, `apply?`, `simp?`, `rw?` |
| automation for equalities/ineqs (recent Lean) | `grind` |

Workflow tips: state helper lemmas about `List.take`/`drop`/`append` lengths first; most
buffer proofs reduce to those plus `omega`. When stuck, look at the goal with `trace_state`
or the infoview, and prefer many small lemmas to one giant proof.

Avoid `native_decide` (trusts the compiler, adds an axiom) and `sorry`/`axiom` for anything
you claim as proved.

### Check which axioms a theorem really uses

The kernel accepting a file is not enough: `sorry`, `native_decide`, `stop`, an `axiom`
declared anywhere (including an imported file) and `opaque`/`partial` models all compile
(some with only a warning). The authoritative check is `#print axioms`:

```lean
#print axioms copyInto_length
-- 'copyInto_length' depends on axioms: [propext, Classical.choice, Quot.sound]
```

The three axioms shown are Lean's standard ones and are fine. Anything else is a red flag:
`sorryAx` means an unfinished proof, `Lean.ofReduceBool` or a name ending in
`native_decide.ax_...` means `native_decide`, and any other name is an assumption someone
declared. A theorem that depends on none shows `does not depend on any axioms`.

Do not write these lines by hand. Generate them and verify the build log:

```
python scripts/audit_proofs.py --emit-axiom-check verification/lean/Verification/AxiomCheck.lean verification/lean
cd verification/lean && lake build 2>&1 | tee ../../build.log && cd ../..
python scripts/audit_proofs.py --check-axiom-log build.log verification/
```

`AxiomCheck.lean` must be imported by the root module so a plain `lake build` prints the
report. Regenerate it when theorems are added; the check fails if a theorem is missing from
the log. The regex scan in `audit_proofs.py` is only a fast first filter: it misses
anything hidden behind a macro or tactic such as `stop`, so never treat a clean scan as
proof of soundness.

## 5. Connecting to real code

- **Rust**: Aeneas translates safe Rust (via Charon) to a Lean model you can prove things
  about, and hax extracts Rust to proof assistants including Lean. Both are young and have
  language-subset limits, so check current docs and scope before promising.
- **Any language, hand-written model**: close the fidelity gap with *differential testing*:
  run the real implementation and the model (compile the Lean `def` with `lake build` into
  an executable, or port it to a tiny reference implementation) on random inputs
  (Hypothesis, fast-check, proptest) and assert equal results. Put this in `tests/`.
- **Contracts in code**: mirror each theorem as an assertion or property test in the real
  language so regressions are caught on every platform.

## 6. Common errors

- `omega could not prove the goal`: missing hypothesis in scope, or nonlinear term; add a
  `have` stating the length facts (`(List.take off dst).length = off`).
- `simp made no progress`: the goal is already in normal form, or you need a specific lemma
  (`simp [List.take_take]`).
- `unsolved goals` after `rw`: `rw` tries `rfl` only; add `simp` or another rewrite.
- Lemma names change between Lean versions: use `exact?` / `rw?` rather than guessing, and
  keep the toolchain pinned.
- Proof relies on a different bracketing (`(a ++ b) ++ c` vs `a ++ (b ++ c)`): `List.append_assoc`.

## 7. Lean in CI

See `ci-integration.md`. In short: pinned `leanprover/lean-action`, `lake build`, run on
ubuntu-latest, then run the audit script with `--check-axiom-log` so the axiom report is
enforced.