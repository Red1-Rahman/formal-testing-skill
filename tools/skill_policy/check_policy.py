#!/usr/bin/env python3
"""Static policy checks for the shipped formal-testing skill.

Checks:
- no install or download-and-run commands under the skill folder, except exact
  documented template lines listed in config.json
- no network imports in skill scripts
- the git subcommand allow-list in check_sync.py is unchanged
- SKILL.md has the required Trust boundary section before Workflow

Requires: Pydantic v2 (pinned in tools/skill_policy/requirements.txt).

Exit codes: 0 clean, 1 findings, 2 usage or configuration error.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

try:
    from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
except ImportError:  # pragma: no cover
    print("error: this checker needs Pydantic v2 (package 'pydantic', version 2 or later)", file=sys.stderr)
    sys.exit(2)

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
REPO_ROOT = Path(__file__).resolve().parents[2]


def _repo_relative(value: str) -> str:
    text = value.replace("\\", "/")
    if (
        "\x00" in value
        or PurePosixPath(text).is_absolute()
        or PureWindowsPath(value).is_absolute()
        or re.match(r"^[A-Za-z]:", text)
    ):
        raise ValueError("must be a repository-relative path")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise ValueError("must be a repository-relative path without '..'")
    return "/".join(parts)


class TrustBoundaryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: NonEmpty
    heading: NonEmpty
    required_text: NonEmpty
    before_heading: NonEmpty

    @field_validator("file")
    @classmethod
    def _file_path(cls, v: str) -> str:
        return _repo_relative(v)


class GitAllowlistConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: NonEmpty
    variable: Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
    subcommands: list[NonEmpty] = Field(min_length=1)

    @field_validator("file")
    @classmethod
    def _file_path(cls, v: str) -> str:
        return _repo_relative(v)

    @field_validator("subcommands")
    @classmethod
    def _unique_subcommands(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("duplicate git subcommands")
        return v


class AllowedCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: NonEmpty
    text: NonEmpty
    reason: NonEmpty

    @field_validator("path")
    @classmethod
    def _allowed_path(cls, v: str) -> str:
        return _repo_relative(v)


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    skill_root: NonEmpty
    trust_boundary: TrustBoundaryConfig
    git_allowlist: GitAllowlistConfig
    network_modules: list[NonEmpty] = Field(min_length=1)
    install_command_patterns: list[NonEmpty] = Field(min_length=1)
    allowed_commands: list[AllowedCommand] = Field(default_factory=list)

    @field_validator("skill_root")
    @classmethod
    def _skill_root(cls, v: str) -> str:
        return _repo_relative(v)

    @field_validator("network_modules")
    @classmethod
    def _unique_modules(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("duplicate network modules")
        return v

    @field_validator("install_command_patterns")
    @classmethod
    def _valid_patterns(cls, v: list[str]) -> list[str]:
        for pattern in v:
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"invalid regular expression {pattern!r}: {exc}") from exc
        return v

    @field_validator("allowed_commands")
    @classmethod
    def _unique_allowed(cls, v: list[AllowedCommand]) -> list[AllowedCommand]:
        keys = [(item.path, item.text) for item in v]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate allowed command entries")
        return v


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: NonEmpty
    path: NonEmpty
    line: int | None = Field(default=None, ge=1)
    message: NonEmpty


def load_config(path: Path) -> PolicyConfig:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read config {path}: {exc}") from exc
    return PolicyConfig.model_validate_json(raw)


def _iter_files(root: Path, directory: str) -> list[Path]:
    base = root / directory
    if not base.is_dir():
        return []
    files = []
    for path in base.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def check_install_commands(root: Path, config: PolicyConfig) -> list[Finding]:
    findings: list[Finding] = []
    patterns = [re.compile(p, re.IGNORECASE) for p in config.install_command_patterns]
    allowed = {(item.path, item.text) for item in config.allowed_commands}
    for path in _iter_files(root, config.skill_root):
        rel = _rel(root, path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or (rel, stripped) in allowed:
                continue
            if any(pattern.search(line) for pattern in patterns):
                findings.append(
                    Finding(
                        rule="install-command",
                        path=rel,
                        line=number,
                        message=f"forbidden install or download-and-run command: {stripped}",
                    )
                )
    return findings


def _network_name_from_import(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        func = node.func
        is_dynamic = (
            (isinstance(func, ast.Name) and func.id == "__import__")
            or (isinstance(func, ast.Attribute) and func.attr in {"__import__", "import_module"})
        )
        if is_dynamic and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                return first.value.split(".")[0]
    return None


def check_network_imports(root: Path, config: PolicyConfig) -> list[Finding]:
    findings: list[Finding] = []
    blocked = set(config.network_modules)
    for path in _iter_files(root, config.skill_root):
        if path.suffix != ".py":
            continue
        rel = _rel(root, path)
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            findings.append(
                Finding(
                    rule="network-import",
                    path=rel,
                    message=f"cannot parse Python script: {exc}",
                )
            )
            continue
        for node in ast.walk(tree):
            names: list[tuple[int, str]] = []
            if isinstance(node, ast.Import):
                for alias in node.names:
                    names.append((node.lineno, alias.name.split(".")[0]))
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.append((node.lineno, node.module.split(".")[0]))
            else:
                name = _network_name_from_import(node)
                if name is not None:
                    names.append((getattr(node, "lineno", 1), name))
            for lineno, name in names:
                if name in blocked:
                    findings.append(
                        Finding(
                            rule="network-import",
                            path=rel,
                            line=lineno,
                            message=f"network module import is not allowed in skill scripts: {name}",
                        )
                    )
    return findings


def _literal_string_set(node: ast.AST) -> list[str] | None:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "frozenset"
        and len(node.args) == 1
        and not node.keywords
    ):
        node = node.args[0]
    if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        values: list[str] = []
        for item in node.elts:
            if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
                return None
            values.append(item.value)
        return values
    return None


def check_git_allowlist(root: Path, config: PolicyConfig) -> list[Finding]:
    spec = config.git_allowlist
    path = root / spec.file
    if not path.is_file():
        return [Finding(rule="git-allowlist", path=spec.file, message="check_sync.py is missing")]
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=spec.file)
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return [Finding(rule="git-allowlist", path=spec.file, message=f"cannot parse check_sync.py: {exc}")]

    assignments: list[ast.AST] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == spec.variable for target in node.targets):
                assignments.append(node.value)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == spec.variable and node.value is not None:
                assignments.append(node.value)

    if len(assignments) != 1:
        return [
            Finding(
                rule="git-allowlist",
                path=spec.file,
                message=f"{spec.variable} must be assigned exactly once, found {len(assignments)} assignments",
            )
        ]
    found = _literal_string_set(assignments[0])
    if found is None:
        return [
            Finding(
                rule="git-allowlist",
                path=spec.file,
                message=f"{spec.variable} must be a literal set or frozenset of strings",
            )
        ]
    expected = set(spec.subcommands)
    if set(found) != expected or len(found) != len(expected):
        return [
            Finding(
                rule="git-allowlist",
                path=spec.file,
                line=assignments[0].lineno,
                message=(
                    f"{spec.variable} changed: expected {sorted(expected)}, "
                    f"found {sorted(found)}"
                ),
            )
        ]
    return []


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    result: list[tuple[int, int, str]] = []
    fence: str | None = None
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            continue
        if fence is not None:
            continue
        match = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if match:
            result.append((index, len(match.group(1)), match.group(2).strip()))
    return result


def check_trust_boundary(root: Path, config: PolicyConfig) -> list[Finding]:
    spec = config.trust_boundary
    path = root / spec.file
    if not path.is_file():
        return [Finding(rule="trust-boundary", path=spec.file, message="SKILL.md is missing")]
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(rule="trust-boundary", path=spec.file, message=f"cannot read SKILL.md: {exc}")]

    headings = _headings(lines)
    trust_entries = [h for h in headings if h[1] == 2 and h[2] == spec.heading]
    if not trust_entries:
        return [
            Finding(
                rule="trust-boundary",
                path=spec.file,
                message=f"missing '## {spec.heading}' section",
            )
        ]
    if len(trust_entries) > 1:
        return [
            Finding(
                rule="trust-boundary",
                path=spec.file,
                line=trust_entries[1][0] + 1,
                message=f"duplicate '## {spec.heading}' section",
            )
        ]

    start, _, _ = trust_entries[0]
    end = len(lines)
    for index, level, _ in headings:
        if index > start and level <= 2:
            end = index
            break
    body = " ".join(" ".join(lines[start + 1 : end]).split())
    required = " ".join(spec.required_text.split())
    findings: list[Finding] = []
    if body != required:
        findings.append(
            Finding(
                rule="trust-boundary",
                path=spec.file,
                line=start + 1,
                message="Trust boundary text does not match the required wording",
            )
        )

    workflow_entries = [h for h in headings if h[1] == 2 and h[2] == spec.before_heading]
    if not workflow_entries:
        findings.append(
            Finding(
                rule="trust-boundary",
                path=spec.file,
                message=f"missing '## {spec.before_heading}' section after Trust boundary",
            )
        )
    elif workflow_entries[0][0] < start:
        findings.append(
            Finding(
                rule="trust-boundary",
                path=spec.file,
                line=start + 1,
                message=f"Trust boundary must appear before '## {spec.before_heading}'",
            )
        )
    return findings


def run_checks(root: Path, config: PolicyConfig) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_install_commands(root, config))
    findings.extend(check_network_imports(root, config))
    findings.extend(check_git_allowlist(root, config))
    findings.extend(check_trust_boundary(root, config))
    return sorted(findings, key=lambda f: (f.path, f.line or 0, f.rule, f.message))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(REPO_ROOT), help="repository root (default: this repository)")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).with_name("config.json")),
        help="policy configuration file",
    )
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args(argv)

    try:
        config = load_config(Path(args.config))
    except (ValueError, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"]) or "<config>"
                print(f"INVALID config {loc}: {err['msg']}", file=sys.stderr)
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"error: repository root does not exist: {root}", file=sys.stderr)
        return 2

    findings = run_checks(root, config)
    if args.json:
        print(json.dumps([f.model_dump() for f in findings], indent=2))
    elif findings:
        for finding in findings:
            location = f"{finding.path}:{finding.line}" if finding.line else finding.path
            print(f"{finding.rule}: {location}: {finding.message}")
        print(f"\n{len(findings)} policy finding(s)")
    else:
        print("OK: skill policy checks passed")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
