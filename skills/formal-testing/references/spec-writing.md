# Writing specifications that mean something

A specification is a precise statement of what must be true for **every** input. Writing it
is the hard part; proving is mostly mechanics. Do this before touching a prover.

## Table of contents
1. Property catalogue
2. From English to quantifiers
3. Worked example: copy bytes from a source into a buffer
4. How specs lie (vacuity traps)
5. Trust ledger and coverage record

## 1. Property catalogue

Pick the ones that apply. Most functions need three or four.

| Kind | Shape | Example |
|---|---|---|
| Safety / no-crash | for all valid inputs, no panic, no out-of-bounds, no overflow | copy never writes past the buffer |
| Functional correctness | output equals a simple reference definition | sort output is sorted and a permutation of input |
| Frame condition | everything not meant to change is unchanged | bytes outside the written window are identical |
| Round-trip | `decode(encode(x)) = x` | serialize then parse returns the original |
| Idempotence | `f(f(x)) = f(x)` | normalize, dedupe, canonicalize |
| Monotonic / ordering | bigger input gives bigger output | counters, versions, timestamps |
| Invariant preservation | invariant holds before, then after every operation | tree stays balanced, ring buffer head < capacity |
| Refinement | fast implementation behaves like a slow obviously-correct model | optimized SIMD scan vs naive loop |
| Error contract | invalid input is rejected exactly when stated | returns error iff `off + n > capacity` |
| Termination | the function always finishes | loops and recursion decrease a measure |

## 2. From English to quantifiers

Write each property as: **for all** (inputs, state) satisfying **precondition**, **result**
satisfies **postcondition**. Then check:
- Every variable is quantified, including lengths and offsets (this is where "infinite
  inputs" come from: lengths are unbounded naturals).
- The precondition is what callers truly guarantee, no stronger. A too-strong precondition
  proves nothing about real callers.
- Behavior outside the precondition is also specified (usually "returns an error"), otherwise
  the function's contract has a hole.
- Integer types are explicit. "Length" in the spec may be unbounded; in the code it is
  `usize`/`uint32`. State what happens at the type's maximum.

## 3. Worked example: copy bytes from a source into a buffer

Code under verification (any language): `copy_into(dst, src, off, n)` copies the first `n`
bytes of `src` into `dst` starting at `off`; it must fail rather than overrun.

Plain-language spec:
1. **Error contract**: succeeds iff `n <= len(src)` and `off + n <= len(dst)`. Otherwise fails and `dst` is unchanged.
2. **Length preserved**: on success, `len(dst)` is unchanged (no growth, no truncation).
3. **Window correct**: on success, `dst[off .. off+n]` equals `src[0 .. n]`.
4. **Frame, left**: on success, `dst[0 .. off]` is unchanged.
5. **Frame, right**: on success, `dst[off+n ..]` is unchanged.
6. **No overflow**: the check `off + n` cannot wrap (state the integer type; with 64-bit
   `usize` and lengths bounded by memory this holds, with 8/16/32-bit sizes it needs a
   guard such as `n <= len(dst) - off` evaluated after `off <= len(dst)`).

Properties 3 to 5 together say "the result is exactly the old buffer with that window
replaced", which is far stronger than any single unit test (10 bytes, 4 bytes, 50 bytes...).
A compile-tested Lean 4 version of 1 to 5 is in `assets/lean-template/Verification/CopyBuffer.lean`.

## 4. How specs lie (vacuity traps)

- **Unsatisfiable precondition**: `requires n > len(src) and n < len(src)` proves everything.
  Always exhibit one concrete input meeting the precondition.
- **Weak postcondition**: "result is a list" or "length is unchanged" alone. Add content properties.
- **Missing frame**: you prove the window is right but not that other bytes are untouched.
- **Assumed-away behavior**: an `axiom`/`assume`/`sorry` hiding the hard case. The audit script finds these.
- **`Nat` instead of machine integers**: overflow cannot happen in the model, so it is never checked.
- **Proving the model, not the code**: if the model drifts from the source, the proof is about fiction. Link model to source by file and function, and re-review on each change.
- **Specification copied from the implementation**: if the spec is the same expression as the code, a bug in the code is a bug in the spec. Specify *what*, not *how* (use a simpler reference).
- **Mutation check**: break the model on purpose (off-by-one, remove a guard). A good spec fails. If it still passes, strengthen it.

## 5. Trust ledger and coverage record

Two files live in `verification/`: a human ledger and a machine-readable coverage record.

### 5a. Human ledger (`verification/README.md`)

```markdown
# Verification ledger

| Component | Property (English) | Tool/version | Verified artifact | Assumptions | Status |
|---|---|---|---|---|---|
| copy_into (src/buf.rs) | success iff in bounds; window = src prefix; outside unchanged | Lean 4.37.1 | MODEL: lean/Verification/CopyBuffer.lean (mirrors src/buf.rs:copy_into) | 8-bit bytes, lengths unbounded Nat, single thread | proved, no sorry |

## Not covered
- Behavior of the allocator, OS I/O errors, concurrency.
- Equivalence of model and Rust source (checked by review and by tests/unit/test_buf.rs).

## Reproduce
cd verification/lean && lake build 2>&1 | tee ../../build.log
python .agents/skills/formal-testing/scripts/audit_proofs.py --check-axiom-log build.log verification/
python .agents/skills/formal-testing/scripts/check_sync.py
```

### 5b. Coverage record (`verification/coverage.json`)

```json
{
  "version": 1,
  "entries": [
    {
      "id": "copy_into",
      "property": "succeeds iff in bounds; window equals src prefix; bytes outside unchanged",
      "tool": "Lean 4.37.1",
      "artifact": "verification/lean/Verification/CopyBuffer.lean",
      "covers": ["src/buf.rs"],
      "synced_commit": "UNSYNCED"
    }
  ]
}
```

- `covers` lists the real source files (or directories) the proof is about. List every file
  whose behavior the model depends on, including helpers it calls, or drift will go unnoticed.
- All paths are relative to the repository root and may not contain `..` or be absolute.
  The scripts work from any directory inside the repository.
- `notes` is an optional free-text field. Any other unknown field is rejected, which catches
  typos such as `cover` for `covers`.
- `synced_commit` starts as `UNSYNCED`. After committing code and proof together, run
  `check_sync.py --mark-synced copy_into` to record the commit. It must be `UNSYNCED` or a
  hex commit hash.
- `check_sync.py` reports `STALE` when any covered file changed since that commit, committed
  or not, including renames. Review the diff against the model, update the proof if behavior
  changed, then `--mark-synced` again. Do not move the commit forward without actually
  comparing.
- It also reports `REVIEW` when the proof artifact itself changed since the synced commit
  (re-run the prover and the audit, then `--mark-synced`). Pass `--strict-artifacts` to make
  that a failure.
- Entries for direct verification (Kani, Verus, Dafny) still apply: `covers` is the annotated
  source, `artifact` is the harness or annotated file.
- Optional: teams that use Pydantic can validate the file with
  `scripts/validate_coverage.py` (typed models, clear error messages, `--json-schema` for
  editor support). It enforces the same rules as `check_sync.py`, which needs only the
  standard library.