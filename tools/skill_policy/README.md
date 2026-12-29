# Skill policy checks

`check_policy.py` checks the shipped skill in `skills/formal-testing/` for:

- install and download-and-run commands, except the two documented placeholder lines in
  `config.json`
- network imports in skill scripts
- changes to the `ALLOWED_GIT_SUBCOMMANDS` allow-list in `check_sync.py`
- a missing or changed `Trust boundary` section in `SKILL.md`

`check_snyk.py` evaluates Snyk Agent Scan v0.6+ JSON output (pinned to v0.7.5 in
`.github/workflows/skill-policy.yml`). It fails on scanner exit codes other than 0 or 1, on
`is_failure` errors, when no skill result is reported, and on any risk not listed in
`accepted-findings.json`. In GitHub Actions, the Snyk job runs only on `workflow_dispatch`
and is non-blocking; the static policy job remains the required check on pull requests,
pushes to `main`, and workflow calls.

## Accepted findings

Every entry in `accepted-findings.json` needs a `risk` name and a non-empty `reason`. The
optional `skill` field limits an entry to one skill name; omit it to accept the risk for any
skill. Entries are validated with Pydantic and duplicate risk/skill pairs are rejected.
Do not add an entry until the finding has been reviewed and the reason is documented.

```json
{
  "version": 1,
  "accepted": [
    {
      "risk": "third_party_content_exposure",
      "reason": "Reviewed risk with the documented trust boundary."
    }
  ]
}
```

## Local commands

```bash
python -m pip install --requirement tools/skill_policy/requirements.txt
python tools/skill_policy/check_policy.py
python -m unittest discover -s tests -v
```

`check_snyk.py` takes the scanner JSON, the scanner exit code, and the accepted-findings
file:

```bash
python tools/skill_policy/check_snyk.py \
  --scan scan.json \
  --exit-code 1 \
  --accepted tools/skill_policy/accepted-findings.json
```
