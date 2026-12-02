# Steps 7–9: the spec layer

Layout inside the Lake project `verification/lean` (three Lean libraries, see `toolchain.md`):
```
Spec/<Section>/<Unit>/Defs.lean        executable definitions (Lean-native types), no Generated import
Spec/<Section>/<Unit>/Statements.lean  statements: `def <name> : Prop`, about the generated functions
Spec/<Section>/Common.lean             definitions several units of the section share (optional)
Generated/<Crate>.lean                 Aeneas output (step 11; or a signature stub, see below)
Bridge/<Section>/<Unit>.lean           proofs: theorem <name>_holds : <name>
Bridge/<Section>/<Unit>/…              more proof files of a large unit (e.g. Lemmas.lean)
```
Project setup, imports and naming of generated functions: `references/toolchain.md` and
`references/aeneas-proving.md`.

**Sections** (ADR-0001 rule 27). A section is a domain area: `Booking` holds slot search and
cancellation rules, `Pricing` the price and discount rules, `Shipping` the delivery rules. One PascalCase
word, chosen in step S and kept in `verification/lean-proof.toml`; `<Unit>` is the unit's name
with its first letter upper-cased (`unit.json` → `lean` has the exact folders and namespaces).
Namespaces follow the folders: `Spec.<Section>.<Unit>`, `Bridge.<Section>.<Unit>`.
- A unit's statements, definitions and proofs stay in its own folder, so the owner finds a rule
  where its domain is. A unit with more than about 12 statements splits them into
  `Statements/<Group>.lean` (e.g. `Statements/Boundaries.lean`); each file is frozen like one.
- A definition two units need goes to `Spec/<Section>/Common.lean` (namespace
  `Spec.<Section>`) when it is written, never copied into both. A frozen definition stays
  where it is: a later unit imports it from the other unit's `Defs.lean` (moving it would change
  the hash of every statement that uses it).
- A unit from before sections (`Spec/<Unit>/`) is moved with `lp spec move` (setup step 6 of
  SKILL.md); never move files by hand.

## Step 7: write and freeze
The owner reads these files: keep every line in `Spec/` at most 100 columns, comments
included (break long statements after `→` or `∧`, indent continuations).

`Defs.lean`:
- Lean-native types only: `Nat`, `Int`, `Bool`, `List`, `Option`, small `structure`s with
  `deriving Repr, BEq, DecidableEq`. No `Float`. No `partial def` (proofs need it total);
  recursion on lists or `Nat` fuel with an explicit bound.
- One **reference function** per entry function that computes the frozen full spec: the
  current behaviour with the bug! fixes applied and nothing else (aspects no source states stay
  as the host does them, see `full_spec_diffs`), written from the cards, plus small predicates
  for the single properties. Keep it close to how a person would state the rule, not to how the
  host code is structured.
- Everything must be computable with `#eval`.
- `validInput`: one per unit, a `def … : Prop` over the Lean-native inputs that states exactly
  the valid ranges of `signature.md` (comparisons, `∧`, `∀ x ∈ xs`), nothing narrower. The full
  functional statement takes its precondition from it, and step 8 evaluates it on every input.

`Statements.lean`:
- `import Spec.<Section>.<Unit>.Defs` and the generated module (`import Generated.<Crate>`).
- One `def <name> : Prop` per frozen card; for an entry function exactly one
  `<fn>_full_spec` of the form "for all valid inputs, the generated function returns `.ok r` and
  `r` (converted to Lean-native types) equals the reference function's result". The two forms
  verified with this Aeneas version (`aeneas-proving.md` §2): `f args ⦃ v => P v ⦄` and
  `∃ v, f args = ok v ∧ P v`, with scalars as `.val` and slices as `xs.val.map (·.val)`.
- The precondition is `validInput` on the converted inputs, e.g.
  `∀ (p : U64) (s c : I64), validInput p.val s.val c.val → …`: the ranges of `signature.md`
  that keep the arithmetic within the Rust types. The proof says nothing about inputs outside
  it, so step 8 checks that every host input lies inside.
- No `variable`, no `sorry`, no proofs in the spec layer.

Before the port exists, make the statements typecheck against a **signature stub**: a Rust
crate with the final signatures and bodies `panic!()`, run through Charon + Aeneas into
`Generated/`. Regenerate from the real port in step 11; the statements don't change.

Then `lp spec unlock` (if not yet); run the step-8 check, and `lp spec freeze` once it passes.
The lock records one hash per statement covering the statement and every spec-layer definition
it uses (names resolve like Lean does: enclosing namespace first, then root, then `open`ed
namespaces, so each unit may have its own `validInput`).

## Step 8: `#eval` consistency check
1. Dump the step-5 inputs: a small vitest/tsx script that replays the same seeded generators
   (same seed) and writes `units/<unit>/evalcheck.expected.json` as
   `[{"i", "input", "expected", "region"}]` (see `run-layout.md`). `expected` = host core
   output; inside a bug! region the intended value and `region` = the outcome id.
   200–1000 inputs are enough; include every boundary example.
2. Write `units/<unit>/EvalCheck.lean`:
   ```lean
   import Spec.<Section>.<Unit>.Defs
   open Spec.<Section>.<Unit>   -- or the namespace of the definitions

   -- `validInput` is a `def … : Prop`: this lets `decide` evaluate it (one binder per argument)
   instance (x : <input type>) : Decidable (validInput x) := by unfold validInput; infer_instance

   def cases : List (Nat × <input type>) := [(0, …), (1, …)]   -- generated from the JSON

   #eval do
     for (i, x) in cases do
       IO.println s!"\{\"i\": {i}, \"valid\": {decide (validInput x)}, \"out\": {toJsonish (reference x)}}"
   ```
   (render the output exactly like the JSON `expected` values: numbers as numbers, lists as
   `[…]`, strings quoted).
3. `lp evalcheck --unit <unit> --lean-file units/<unit>/EvalCheck.lean --expected units/<unit>/evalcheck.expected.json`
   Any mismatch → fix `Defs.lean` (off-by-one, half-open vs closed, rounding) → step 7 again.
   Any `"valid": false` → `validInput` is narrower than what the host passes (widen it to the
   ranges of `signature.md`), or a generator leaves `signature.md` (fix the generator) → step 7
   again. For an entry function `lp evalcheck` also requires every row to print `valid` and the
   full-spec statement to use `validInput`.
   Record `"eval_check": "pass"` in statements.json.

## Step 9: back-translation
`lp package --unit <unit> --role backtranslate --all` builds one package per statement in
`statements.json` (`--statement <name>` for a single one), each with only the statement and the
definitions it uses (doc comments stripped). Spawn
`lean-proof:back-translator` with that path; save its JSON to
`units/<unit>/backtranslation/<name>.json`. Compare with the source card(s):
- precondition, guarantee and every boundary must say the same;
- recompute the translator's examples with the card's wording: same results?

Mismatch → the statement says something else than the card: rewrite (step 7). Match → write
the plain-language text (precondition + guarantee + not covered) to a file and
`lp spec stamp --statement <name> --text-file <file>`. Doc comments don't change the hash, so no
re-freeze is needed; `lp spec stamp` wraps the text at 100 columns. `lp spec check` must
report "spec layer ok" at the end.
