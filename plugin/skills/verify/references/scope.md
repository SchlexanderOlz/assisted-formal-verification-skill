# Step S: from a repo scope to units

The skill is invoked with a **scope**: paths or globs inside the repository (default: all of
it). Step S turns the scope into the units the pipeline verifies. Skip it when the owner named
units (`--unit`).

## 1. Inventory
`lp scope --run <run>` lists every function in the scope's source files (tests, generated code,
`node_modules`, `dist`, `verification/` and the like are left out) and writes
`<run>/scope.json`:

| Field | Meaning |
|---|---|
| `name`, `file`, `lines`, `loc` | where it is and how long |
| `exported`, `async`, `params`, `returns`, `doc` | its signature and docstring |
| `io` | IO or ambient state seen in the body (data access, network, clock, randomness, globals) |
| `used_in_files` | other source files that mention it |
| `intent_mentions` | intent files that mention the function by name |
| `topic_in_intent` | intent files that talk about the words of its name (a hint only) |

The inventory decides nothing. Read the headings of the intent sources (decisions, docs,
rules, legal texts) to know which business rules exist, then match rules to functions.

## 2. Choose
Select **entry functions** that:
1. hold business rules whose mistakes cost money, time, legal trouble or trust: prices, fees,
   discounts, taxes, totals, availability and capacity, eligibility and permissions, deadlines
   and periods, limits and quotas, state transitions;
2. have something said about them in the intent sources (a decision, a documented rule, a
   legal clause). A function no source talks about can still be selected (its outcomes will
   mostly be "current behaviour, not confirmed"), but rank it lower;
3. are pure, or can be split into a loader and a pure core in step 0 (IO at the edges, rules in
   the middle). If the rules are tangled with IO throughout, skip it and say why;
4. are small enough to port and prove: the pure core with its callees roughly within a few
   hundred lines. Bigger: select a smaller entry function inside it, or skip with the reason.

Do not select: routes, controllers and handlers that only wire calls together (they are the
callers; their checks become `caller_responsibilities` and assumptions of the units they
call), data access, formatting and rendering, logging, generic utilities (date parsing, string
helpers) unless a rule lives there.

Units and callees: the callees of an entry function belong to its unit (Agent 1 reads them,
the port includes them). A callee becomes a **helper** unit only when it holds a rule of its
own that several entry functions use.

Rank the candidates by criticality, evidence in the sources, and how small and pure the core
is; select at most `--max-units` entry functions (default 5). The rest are the next candidates.

Give every selected unit a **section**: the domain area its rules belong to, as the owner would
name it (`Booking` for slot search and cancellation, `Pricing` for prices and discounts,
`Shipping` for delivery rules). One PascalCase word; units of one area share it, a helper goes where
its entry function is. Its Lean files go to `Spec/<Section>/<Unit>/` and `Bridge/<Section>/`
(`lean-spec.md`), so the proofs of one area stay together as more units are added. A unit
`verification/lean-proof.toml` already places keeps that section. Prefer the sections the
repository already has (`lp spec layout`) over new ones.

## 3. Record
Write `<run>/selection.json`, listing **every** candidate of `scope.json` with a decision and a
one-line reason (the owner reads them in the review):

```json
{
  "scope": ["src/"],
  "max_units": 5,
  "candidates": [
    {"name": "f", "file": "src/a.ts", "lines": "10-40", "decision": "selected", "kind": "entry",
     "section": "Booking", "reason": "computes the fee from the dated cancellation policy; pure"},
    {"name": "g", "file": "src/routes/a.ts", "decision": "skipped",
     "reason": "route: loads data and calls f; its check is a caller responsibility of f"}
  ]
}
```

Then `lp units apply --run <run>`: it checks the file (every selected function exists in its
file, inside the scope, unique names, a section each and the one the config already gives, at
most `max_units` entry functions), adds the units with their sections to
`verification/lean-proof.toml` and creates their unit directories. Log the selection in
`log.md`. Continue with step 0 for every selected unit.
