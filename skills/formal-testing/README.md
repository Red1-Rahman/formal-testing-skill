# formal-testing skill

Author: [Red1-Rahman](https://github.com/Red1-Rahman)

Formal testing means proving software correct for all inputs, not just sampled ones. Portable, tool-agnostic skill that teaches a coding agent to turn software behavior into
precise specifications, prove them for all inputs (Lean 4, Dafny, Kani, Verus, CBMC...),
and run the proofs in CI next to unit/integration/e2e tests.

## Install (any project)

Copy this folder to:

```
<your-project>/.agents/skills/formal-testing/
```

Then make your agent aware of it. The skill is plain Markdown (`SKILL.md`), so it works
anywhere an agent can read a file. Agent tools differ in which folders they auto-load, and
this changes often, so check your tool's docs. The universal fallback below works for all
of them.

### Universal: add 4 lines to `AGENTS.md` (or your tool's instruction file)

```markdown
## Formal testing
For verifying code with proofs, formal specs, Lean 4, Dafny, Kani, model checking, or
"prove this for all inputs", read `.agents/skills/formal-testing/SKILL.md` first
and follow it. Proofs live in `verification/`.
```

| Tool | Where to put the pointer / skill |
|---|---|
| Claude Code | Auto-loads skills from `.claude/skills/`; either copy/symlink the folder there or use the `AGENTS.md`/`CLAUDE.md` pointer (`CLAUDE.md` can contain `@AGENTS.md`) |
| Codex CLI | `AGENTS.md` pointer (also check whether your version loads `.agents/skills/`) |
| GitHub Copilot | `.github/copilot-instructions.md` or `AGENTS.md` pointer |
| opencode | `AGENTS.md` pointer (also check for `.agents/skills/` discovery) |
| Cursor | `AGENTS.md` pointer or a `.cursor/rules/formal-testing.mdc` rule that says the same |
| Antigravity | `AGENTS.md`/workspace rule pointer |
| claude.ai web chat | Upload the zip as a skill under Settings, or paste `SKILL.md` and attach the `references/` files you need. With Code Execution and File Creation enabled, Claude has a sandbox shell and can run `lake build` and the audit script, but its network is allow-listed, so installing a prover may need a workaround (see `SKILL.md`). With it disabled, Claude can write specs and proofs but cannot machine-check them; run the commands it gives you locally |
| Gemini CLI | `npx skills add Red1-Rahman/formal-testing-skill -a gemini-cli`, or copy to `.agents/skills/` (or `.gemini/skills/` on versions that use it) |
| Kimi Code CLI | Reads `.agents/skills/` at the repo root natively; `npx skills add Red1-Rahman/formal-testing-skill -a kimi-code-cli` also works |

A symlink avoids duplicates on macOS/Linux: `ln -s ../.agents/skills/formal-testing .claude/skills/formal-testing`.
On Windows use `mklink /D` (needs Developer Mode or admin) or just copy the folder.

## Use

Ask in natural language, for example:
- "Formally verify `copy_into` in `src/buffer.rs` so it can never write out of bounds."
- "Write a spec for my `parse_header` function and prove round-trip with its encoder."
- "Add a verification job to ci.yml."

## What is in here

| Path | Purpose |
|---|---|
| `SKILL.md` | the workflow the agent follows |
| `references/` | spec-writing guide (with the Tier 0 checklist), tool selection by language, Lean 4 guide, CI recipes (add a job or standalone workflow), pre-handoff checklist |
| `assets/lean-template/` | Lean 4 project with a compile-tested buffer-copy proof (pinned Lean v4.37.1) |
| `assets/tier0/` | runnable Tier 0 property-test template (needs `hypothesis`): ties, boundaries, mutant checks |
| `scripts/audit_proofs.py` | fails on `sorry`/`axiom`/`admit`/`Admitted`/`assume` etc. and verifies Lean's `#print axioms` report (Python 3 only, any OS) |
| `scripts/check_sync.py` | flags proofs whose covered code changed since they were last confirmed (needs git, works from any subdirectory) |
| `scripts/validate_coverage.py` | optional: validates `coverage.json` with Pydantic and prints its JSON Schema (needs `pydantic>=2`) |

## Honest limits

A proof guarantees only what the spec states, about the thing it was applied to. A Lean
proof of a hand-written model says nothing about the real code unless the model is faithful
(use Aeneas/hax for Rust, or differential tests). The skill makes the agent state both gaps
in every report. Keep your existing tests: they check the assumptions the proofs rely on.