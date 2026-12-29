#!/usr/bin/env python3
"""Evaluate Snyk Agent Scan v0.6+ JSON output against an accepted-findings list.

This targets the v0.7.5 scan JSON schema (the risk-based 2026-07-10 API):
- scan_path_responses[] holds path, server_risks[], skill_risks[], and errors.
- risk_indexes maps risk names to objects with score and evidence.
- error.is_failure is true for operational failures (X001-X009 mapping).

The checker fails on scanner errors and on any finding not listed in the accepted
findings JSON. Each accepted entry must include a non-empty reason.

Exit codes: 0 accepted or clean, 1 scanner error or unaccepted finding,
2 invalid accepted-findings file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Annotated, Literal

try:
    from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator
except ImportError:  # pragma: no cover
    print("error: this checker needs Pydantic v2 (package 'pydantic', version 2 or later)", file=sys.stderr)
    sys.exit(2)

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AcceptedFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk: NonEmpty = Field(description="Snyk Agent Scan risk name, for example third_party_content_exposure.")
    reason: NonEmpty = Field(description="Why this finding is accepted.")
    skill: str | None = Field(default=None, description="Optional skill name; omit to accept the risk for any skill.")


class AcceptedFindings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    accepted: list[AcceptedFinding] = Field(default_factory=list)

    @field_validator("accepted")
    @classmethod
    def _unique_entries(cls, entries: list[AcceptedFinding]) -> list[AcceptedFinding]:
        keys = [(entry.risk, entry.skill) for entry in entries]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate accepted finding entries")
        return entries


class ScanError(BaseModel):
    model_config = ConfigDict(extra="allow")

    message: str | None = None
    is_failure: bool | None = None
    category: str | None = None


class RiskIndicator(BaseModel):
    model_config = ConfigDict(extra="allow")

    score: int = Field(ge=0, le=1000)
    evidence: str | None = None


class ComponentRisk(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    error: ScanError | None = None
    risk_indexes: dict[str, RiskIndicator] = Field(default_factory=dict)


class ScanPathResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: str | None = None
    client: str | None = None
    error: ScanError | None = None
    server_risks: list[ComponentRisk] = Field(default_factory=list)
    skill_risks: list[ComponentRisk] = Field(default_factory=list)


class ScanResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    scan_path_responses: list[ScanPathResponse]


class SnykFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["scanner-error", "unaccepted-finding"]
    path: str | None = None
    component: str | None = None
    risk: str | None = None
    score: int | None = None
    message: NonEmpty


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[SnykFinding] = Field(default_factory=list)
    accepted_hits: list[str] = Field(default_factory=list)
    total_risks: int = 0


def load_accepted(path: Path) -> AcceptedFindings:
    raw = path.read_text(encoding="utf-8")
    return AcceptedFindings.model_validate_json(raw)


def _error_text(error: ScanError | None) -> str:
    if error is None:
        return "unknown scanner error"
    parts = []
    if error.category:
        parts.append(error.category)
    if error.message:
        parts.append(error.message)
    return ": ".join(parts) or "unknown scanner error"


def _is_failure(error: ScanError | None) -> bool:
    # Fail closed: only an explicit is_failure=false error is informational.
    return error is not None and error.is_failure is not False


def evaluate(scan: ScanResponse, exit_code: int, accepted: AcceptedFindings) -> Report:
    findings: list[SnykFinding] = []
    accepted_hits: list[str] = []
    total_risks = 0

    if exit_code not in (0, 1):
        findings.append(
            SnykFinding(
                kind="scanner-error",
                message=(
                    f"Snyk Agent Scan exited with code {exit_code}; "
                    "see the exit code reference in Snyk Agent Scan v0.7.5 docs"
                ),
            )
        )

    if not scan.scan_path_responses:
        findings.append(
            SnykFinding(
                kind="scanner-error",
                message="scan JSON has no scan_path_responses entries",
            )
        )

    skill_components = 0
    for path_response in scan.scan_path_responses:
        path_name = path_response.path or "<unknown path>"
        if _is_failure(path_response.error):
            findings.append(
                SnykFinding(
                    kind="scanner-error",
                    path=path_name,
                    message=f"path-level operational failure: {_error_text(path_response.error)}",
                )
            )
        components = [("server", item) for item in path_response.server_risks]
        components.extend(("skill", item) for item in path_response.skill_risks)
        for kind, component in components:
            if kind == "skill":
                skill_components += 1
            component_name = component.name or "<unnamed>"
            if _is_failure(component.error):
                findings.append(
                    SnykFinding(
                        kind="scanner-error",
                        path=path_name,
                        component=component_name,
                        message=f"{kind} operational failure: {_error_text(component.error)}",
                    )
                )
            for risk_name, indicator in sorted(component.risk_indexes.items()):
                total_risks += 1
                matches = [
                    entry
                    for entry in accepted.accepted
                    if entry.risk == risk_name and (entry.skill is None or entry.skill == component_name)
                ]
                if matches:
                    label = f"{component_name}:{risk_name} ({indicator.score}/1000)"
                    if label not in accepted_hits:
                        accepted_hits.append(label)
                    continue
                findings.append(
                    SnykFinding(
                        kind="unaccepted-finding",
                        path=path_name,
                        component=component_name,
                        risk=risk_name,
                        score=indicator.score,
                        message=(
                            f"unaccepted {kind} risk {risk_name} on {component_name} "
                            f"(score {indicator.score}/1000): {indicator.evidence or 'no evidence text'}"
                        ),
                    )
                )

    if skill_components == 0:
        findings.append(
            SnykFinding(
                kind="scanner-error",
                message="scan JSON reported no skill results; expected the formal-testing skill to be scanned",
            )
        )
    if exit_code == 1 and total_risks == 0 and not any(f.kind == "scanner-error" for f in findings):
        findings.append(
            SnykFinding(
                kind="scanner-error",
                message="Snyk Agent Scan exited 1 without reporting any risks or operational errors",
            )
        )

    return Report(findings=findings, accepted_hits=accepted_hits, total_risks=total_risks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scan", required=True, help="path to Snyk Agent Scan --json output")
    parser.add_argument("--exit-code", required=True, type=int, help="Snyk Agent Scan process exit code")
    parser.add_argument(
        "--accepted",
        default=str(Path(__file__).with_name("accepted-findings.json")),
        help="accepted-findings JSON file",
    )
    args = parser.parse_args(argv)

    try:
        accepted = load_accepted(Path(args.accepted))
    except OSError as exc:
        print(f"error: cannot read accepted findings: {exc}", file=sys.stderr)
        return 2
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "<file>"
            print(f"INVALID accepted findings {loc}: {err['msg']}", file=sys.stderr)
        print(f"error: {exc.error_count()} problem(s) in {args.accepted}", file=sys.stderr)
        return 2

    scan_path = Path(args.scan)
    try:
        raw = scan_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"scanner-error: cannot read scan output {scan_path}: {exc}", file=sys.stderr)
        return 1
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"scanner-error: scan output is not valid JSON: {exc}", file=sys.stderr)
        return 1
    try:
        scan = ScanResponse.model_validate(payload)
    except ValidationError as exc:
        print("scanner-error: scan output does not match the Snyk Agent Scan v0.6+ schema", file=sys.stderr)
        for err in exc.errors()[:10]:
            loc = ".".join(str(p) for p in err["loc"]) or "<file>"
            print(f"  {loc}: {err['msg']}", file=sys.stderr)
        return 1

    report = evaluate(scan, args.exit_code, accepted)
    if report.findings:
        for finding in report.findings:
            location = finding.path or "<scan>"
            if finding.component:
                location += f" [{finding.component}]"
            print(f"{finding.kind}: {location}: {finding.message}")
        print(f"\n{len(report.findings)} Snyk policy finding(s)")
        return 1

    if report.accepted_hits:
        print(
            f"OK: {report.total_risks} Snyk risk(s) reported and accepted: "
            + ", ".join(report.accepted_hits)
        )
    else:
        print("OK: Snyk Agent Scan reported no risks and no operational failures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
