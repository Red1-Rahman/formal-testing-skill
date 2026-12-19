#!/usr/bin/env python3
"""Scan proof files for escape hatches that make a "verified" claim untrustworthy.

Dependency-free, cross-platform (Windows/macOS/Linux). Works on Lean 4, Rocq/Coq,
Isabelle, Dafny and Verus/Rust proof files.

Usage:
    python audit_proofs.py [PATH ...]        # default: ./verification
    python audit_proofs.py --allow-file ALLOW.txt verification/

An allow-list line is "relative/path:LINE:token" (copy it from the report) and marks a
finding as reviewed and justified in the trust ledger. Exit code: 0 clean, 1 findings,
2 usage error.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# extension -> list of (token, regex, why it matters)
RULES = {
    ".lean": [
        ("sorry", r"\bsorry\b", "unfinished proof; the theorem is NOT proved"),
        ("admit", r"\badmit\b", "unfinished proof"),
        ("axiom", r"^\s*(?:private\s+|protected\s+)?axiom\b", "assumed without proof"),
        ("native_decide", r"\bnative_decide\b", "trusts compiler output, adds an axiom"),
        ("implemented_by/extern", r"@\[(?:[^\]]*\b)?(?:implemented_by|extern)\b",
         "executable code may differ from the logical definition"),
        ("unsafe", r"^\s*unsafe\b|\bunsafeCast\b", "bypasses the type system"),
        ("sorryAx", r"\bsorryAx\b", "explicit use of the sorry axiom"),
    ],
    ".v": [
        ("Admitted", r"\bAdmitted\b", "unfinished proof"),
        ("admit", r"\badmit\b", "unfinished proof"),
        ("Axiom", r"^\s*(?:Axiom|Parameter|Conjecture)\b", "assumed without proof"),
    ],
    ".thy": [
        ("sorry", r"\bsorry\b", "unfinished proof"),
        ("oops", r"\boops\b", "abandoned proof"),
        ("axiomatization", r"\baxiomatization\b", "assumed without proof"),
    ],
    ".dfy": [
        ("assume", r"\bassume\b", "assumed without proof"),
        ("axiom", r"\{:\s*axiom\s*\}", "assumed without proof"),
        ("verify false", r"\{:\s*verify\s+false\s*\}", "verification disabled"),
        ("extern", r"\{:\s*extern", "body not verified"),
    ],
    ".rs": [
        ("admit/assume", r"\b(?:admit|assume)\s*\(", "assumed without proof (Verus)"),
        ("external_body", r"#\[\s*verifier::external(?:_body)?\b|#\[\s*verifier::trusted\b|external_body",
         "body trusted, not verified (Verus)"),
        ("kani::assume(false)", r"kani::assume\(\s*false\s*\)", "makes the harness vacuous"),
    ],
}
# Rust files are only scanned if they look like proof code.
RUST_PROOF_HINT = re.compile(r"verus!|kani::|#\[kani|vstd::")

SKIP_DIRS = {".git", ".lake", "build", "target", "node_modules", "__pycache__", ".venv", "venv", "_build"}


def strip_comments(ext: str, line: str, in_block: list[bool]) -> str:
    """Best-effort comment removal so mentions in docs do not trigger findings."""
    if ext in (".lean", ".v", ".thy", ".dfy", ".rs"):
        # block comments: /- -/ (Lean), (* *) (Coq/Isabelle), /* */ (Dafny/Rust)
        pairs = {".lean": ("/-", "-/"), ".v": ("(*", "*)"), ".thy": ("(*", "*)"),
                 ".dfy": ("/*", "*/"), ".rs": ("/*", "*/")}[ext]
        start, end = pairs
        out, i = [], 0
        while i < len(line):
            if in_block[0]:
                j = line.find(end, i)
                if j == -1:
                    return "".join(out)
                in_block[0] = False
                i = j + len(end)
            else:
                j = line.find(start, i)
                if j == -1:
                    out.append(line[i:])
                    break
                out.append(line[i:j])
                in_block[0] = True
                i = j + len(start)
        line = "".join(out)
        marker = "--" if ext == ".lean" else "//" if ext in (".dfy", ".rs") else None
        if marker and marker in line:
            line = line.split(marker, 1)[0]
    return line


def scan_file(path: Path):
    ext = path.suffix.lower()
    rules = RULES.get(ext)
    if not rules:
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"warning: cannot read {path}: {e}", file=sys.stderr)
        return []
    if ext == ".rs" and not RUST_PROOF_HINT.search(text):
        return []
    findings, in_block = [], [False]
    for n, raw in enumerate(text.splitlines(), 1):
        line = strip_comments(ext, raw, in_block)
        for token, rx, why in rules:
            if re.search(rx, line):
                findings.append((n, token, why, raw.strip()))
    return findings


def iter_files(roots):
    for root in roots:
        p = Path(root)
        if p.is_file():
            yield p
            continue
        for f in sorted(p.rglob("*")):
            if f.is_file() and not (set(f.parts) & SKIP_DIRS) and f.suffix.lower() in RULES:
                yield f


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", default=["verification"])
    ap.add_argument("--allow-file", help="file of reviewed findings: path:LINE:token per line")
    args = ap.parse_args()

    missing = [p for p in args.paths if not Path(p).exists()]
    if missing:
        print(f"error: path not found: {', '.join(missing)}", file=sys.stderr)
        return 2

    allowed = set()
    if args.allow_file:
        try:
            for ln in Path(args.allow_file).read_text(encoding="utf-8").splitlines():
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    allowed.add(ln.replace("\\", "/"))
        except OSError as e:
            print(f"error: cannot read allow file: {e}", file=sys.stderr)
            return 2

    total, scanned = 0, 0
    for f in iter_files(args.paths):
        scanned += 1
        for n, token, why, src in scan_file(f):
            key = f"{f.as_posix()}:{n}:{token}"
            if key in allowed:
                continue
            total += 1
            print(f"{key}\n    {why}\n    > {src}")
    if total:
        print(f"\nFAIL: {total} proof escape hatch(es) in {scanned} file(s). "
              "Remove them, or justify in the trust ledger and add to the allow file.")
        return 1
    print(f"OK: no proof escape hatches in {scanned} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
