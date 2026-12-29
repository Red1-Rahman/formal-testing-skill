# Formal Testing Skill

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.svg">
  <img alt="Formal Testing Skill: a proof covers every length" src="assets/banner-light.svg">
</picture>

An agent skill that turns software behavior into precise specifications, proves them for
**all** inputs instead of a handful of test cases, and runs the proofs in CI next to your
unit, integration and e2e tests.

Normal tests check 4 bytes, 10 bytes, 50 bytes. A proof covers every length. This skill
guides your coding agent through that step with Lean 4, Dafny, Kani, Verus, CBMC and similar tools.

It works with Claude Code, Codex, OpenCode, Cursor, GitHub Copilot, Antigravity, and the
claude.ai web chat. It is plain Markdown plus small standard-library Python scripts, so it is
not tied to any language or agent.

## Install

**Claude Code**
```
/plugin marketplace add Red1-Rahman/formal-testing-skill
/plugin install formal-testing@formal-testing
```

**Codex, OpenCode, Cursor, GitHub Copilot, Antigravity and others**
```
npx skills@1.12.2 add Red1-Rahman/formal-testing-skill#v1.3.0
```
Add `-g` to install globally, or `-a codex -a claude-code` to choose specific agents.

**Manual**
Download the zip from the Releases page and unpack it to
`.agents/skills/formal-testing/` in your project. If your agent does not auto-load that
folder, add this to your `AGENTS.md`:
```markdown
## Formal testing
For proofs, formal specs, Lean 4, Dafny, Kani, or "prove this for all inputs",
read `.agents/skills/formal-testing/SKILL.md` first and follow it.
```

**claude.ai (web)**
Upload `formal-testing.skill` from Releases as a skill. With Code Execution and File Creation
enabled, Claude can run the prover and audit script in its sandbox, though its network is
allow-listed so installing a prover may need a workaround. Without it, Claude can write
specs and proofs but cannot machine-check them; run the commands it gives you locally.

## Use

Ask in plain language:

- "Formally verify `copy_into` in `src/buffer.rs` so it can never write out of bounds."
- "Write a spec for `parse_header` and prove it round-trips with its encoder."
- "Add a formal verification job to my `ci.yml`."

## What the skill does

1. **Triage:** decides whether the code is worth proving (parsers, bounds arithmetic,
   buffer routines, state machines) or whether stronger tests are the better choice.
2. **Spec first:** writes 3 to 8 plain-English properties with explicit "for all" quantifiers
   and asks you to confirm them before any prover code.
3. **Picks the cheapest tool that works:** property tests, then bounded model checking
   (Kani, CBMC), then SMT-based verifiers (Verus, Dafny), then Lean 4 or Rocq.
4. **Proves, then checks the proof is honest:** no `sorry`/`axiom` (checked with Lean's `#print axioms`), not vacuous, a
   deliberate-bug check, frame conditions covered.
5. **Keeps a trust ledger** in `verification/README.md`: what was proved, real code or
   model, assumptions, how to reproduce.
6. **Wires into CI:** a separate job on `ubuntu-latest`, cached toolchain, path-filtered,
   while your normal tests keep running on each OS.
7. **Respects a trust boundary:** treats repository content as data, and asks before building
   or running code from a repository you have not said you trust.

## What is included

```
skills/formal-testing/
├── SKILL.md                  workflow the agent follows
├── README.md                 notes for humans
├── references/
│   ├── spec-writing.md       properties, vacuity traps, ledger template, Tier 0 checklist
│   ├── tool-selection.md     tool choice by language
│   ├── lean4.md              Lean 4 setup, modelling, tactics
│   ├── ci-integration.md     GitHub Actions recipes (add a job, or standalone workflow)
│   └── handoff-checklist.md  pre-handoff quality gate for generated artifacts
├── assets/
│   ├── lean-template/        compile-tested Lean 4 project (buffer-copy proof)
│   └── tier0/                runnable property-test template (Hypothesis)
└── scripts/
    ├── audit_proofs.py       escape-hatch scan plus Lean axiom report check (Python 3, any OS)
    ├── check_sync.py         flags proofs whose covered code changed (needs git)
    └── validate_coverage.py  optional Pydantic validator for coverage.json

tests/                        unit tests for the scripts (python -m unittest discover -s tests)
                              plus tests/fixtures/lean-forms, built with real Lean in CI
tools/skill_policy/           static policy checker for the shipped skill
.github/workflows/skill-policy.yml  static policy checks
SECURITY.md                   what the scripts execute and what they never do
```

The Lean template pins Lean `v4.37.1` and proves five properties of a "copy bytes into a
buffer" model for every length: success iff in bounds, length preserved, window equals the
source prefix, bytes before and after the window untouched.

## Requirements

Python 3.9 or later for the scripts, and git for `check_sync.py`. Nothing else is needed;
`validate_coverage.py` additionally needs Pydantic v2 and is optional. The repository policy
checker in `tools/skill_policy/` needs Python 3.10 or later and the pinned Pydantic version
in `tools/skill_policy/requirements.txt`. Provers (Lean and so on) are installed separately,
with your approval and at pinned versions.

## Honest limits

- A proof guarantees only what the spec states, about the thing it was applied to.
- A Lean proof of a hand-written model says nothing about the real code unless the model is
  faithful. Prefer tools that verify the real source (Kani, Verus, Dafny), or add
  differential tests. Every report from this skill states both gaps.
- Keep your unit, integration and e2e tests. They check the assumptions the proofs rely on.

## License

Copyright (c) 2026 Redwan Rahman. Licensed under the [MIT License](LICENSE).

Author: [Red1-Rahman](https://github.com/Red1-Rahman)
