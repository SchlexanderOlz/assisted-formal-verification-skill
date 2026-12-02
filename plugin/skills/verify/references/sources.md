# Sources of truth (setup, before step S)

Agent 2 learns what the code should do only from what you put into its package. Collect the
sources before step S (the selection reads them too) and record every one with `lp sources`;
the review lists each source, where it came from and why, and what was left out.

## 1. Named by the owner
- `--source <path>` on the invocation (repeatable) and the paths in `[intent] sources` of
  `verification/lean-proof.toml`. Record each: `lp sources add --run <run> --name <short> --path <path>
  --given-by owner --reason "named by the owner"`. A folder outside the repository (a local notes
  vault, a shared drive) is snapshotted into the run by `lp sources add` itself.
- `--source <connector>:<location>` (or such an entry in the config), e.g. `notes:Projects/Shop/decisions`:
  fetch that location through the connector as in section 3 and record it with `--given-by owner`.
- `verification/decisions/`: the owner's answers to earlier reviews (`lp decision add`, one
  dated file each). The scan lists it first with `"use": "always, --given-by owner"`; record it
  every time: `lp sources add --run <run> --name decisions --path verification/decisions
  --given-by owner --reason "the owner's answers to earlier reviews"`. A decision there is as
  binding as any decision of the owner, and newer than the documents it answers.

## 2. The repository
`lp sources scan --run <run>` lists candidate folders and files (docs, decisions, ADRs, legal
texts, rules, specs, site and FAQ texts, and every text file at the repository root such as
`PRODUCT.md` or `FEATURES.md`) with file count, newest date and first titles. Use those that
state what the code in the scope should do: business rules, decisions, terms, policies, texts
customers see. Skip generated API references, setup and release guides, other products' docs,
and audit or code-review reports that describe what the code does (that is current behaviour,
and it would break Agent 2's blindness): `lp sources skip --run <run> --path <path> --reason "…"`.
Every candidate gets a decision.

## 3. Connectors (on by default; `--no-connectors` turns this off)
Look at this session's tools for connectors that hold notes, documents or decisions: a notes
vault, a wiki, a docs drive, a ticket system where decisions are recorded (tool names like
`mcp__<server>__search…`, `…read…`, `…fetch…`; load deferred tool schemas with the tool search
first). Code hosts, mail, chat, calendars and accounting tools are not sources of truth here.
- **Search, don't sweep.** Query the project's name (repository and product name from the README)
  and the scope's topics (the business words in the scope's folder and function names), about ten
  queries per connector. Prefer places that look like a project's decisions, rules, specs and
  policies.
- **Read only what states intended behaviour of this product**, at most 50 notes per connector.
  A note that quotes the scope's code is not intent: leave it out (blindness).
- **Snapshot each note verbatim** to `<run>/sources/<connector>/<date>-<slug>.md`, starting with
  ```
  ---
  origin: <connector>:<note path or URL>
  date: <the note's own date (created or decided), from its metadata or name; omit if none>
  ---
  ```
  Dates matter: newer decisions override older ones.
- Record it: `lp sources add --run <run> --name <connector> --path .lean-proof/runs/<run>/sources/<connector>
  --from-connector --origin "<connector>: <where you searched>" --given-by scan --reason "…"`
  (`owner` for a location the owner named), and the search itself:
  `lp sources connector --run <run> --name <connector> --query "…" --query "…" --result "N found, M used"`.
- No such connector in this session: `lp sources connector --run <run> --name none --result "none available
  in this session"`; with `--no-connectors`: `--name off --result "turned off with --no-connectors"`.
- **Read-only.** Never create, edit or move anything in a connector. Snapshots stay in the run
  directory (gitignored); never copy them into the repository.

## 4. Check
`lp sources show --run <run>`. With no source at all, say in the review that the intended
behaviour is unknown: the run can then only report current behaviour. Continue with step S.

Agent 2 never gets a connector or a path outside its package; the guard blocks connector tools for
the blind agents and the scout.
