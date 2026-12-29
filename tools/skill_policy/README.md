# Skill policy checks

`check_policy.py` checks the shipped skill in `skills/formal-testing/` for:

- install and download-and-run commands, except the two documented placeholder lines in
  `config.json`
- network imports in skill scripts
- changes to the `ALLOWED_GIT_SUBCOMMANDS` allow-list in `check_sync.py`, which must be
  `rev-parse`, `diff`, `status`, and `ls-tree`
- a missing or changed `Trust boundary` section in `SKILL.md`

In GitHub Actions, the static policy job runs on pull requests, pushes to `main`, and
workflow calls. It is the only check in `.github/workflows/skill-policy.yml`.

## Local commands

```bash
python -m pip install --requirement tools/skill_policy/requirements.txt
python tools/skill_policy/check_policy.py
python -m unittest discover -s tests -v
```
