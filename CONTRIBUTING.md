# Working on this repo (humans and agents)

- `plugin/` is the product (skill `verify`, agents, guard hook, `lp` CLI). `eval/` measures it.
  `tests/` are the deterministic unit tests (`uv run --with pytest python -m pytest tests -q`).
- **Never put fixture knowledge into `plugin/`**: no fixture function names, domain words or
  numbers, not even as examples (`python3 eval/harness/leakcheck.py`). Improve the skill's
  general behaviour; the loop is described in `eval/IMPROVING.md`.
- Never read `eval/fixtures/*/ground-truth/` from inside a skill run, and never edit the ground
  truth to make a run pass. A fixture fix gets its own commit with the reason.
- Eval runs cost money (nested Claude sessions). Prefer `--profile quick` and `--units` subsets
  while iterating; run the full profile to confirm.
- Nested runs use `dontAsk` with an allowlist (`eval/harness/run.py`), never bypassed
  permissions on a developer machine.
- Toolchain (Lean, Aeneas, Charon): `bash plugin/toolchain/install.sh`, then `source plugin/toolchain/env.sh`.
- Changes to `eval/`, `tests/` or `.github/` are harness changes: say so in the PR and ask the
  owner for the `harness-change` label. The PR eval measures with the base commit's harness.
