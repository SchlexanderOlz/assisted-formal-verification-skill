# Proving Aeneas-generated Lean code

These notes cover Aeneas `nightly-2026.12.02-c5d8af8` (Charon 0.1.332) with Lean `v4.36.0`.
Every Lean snippet here compiled with no `sorry`: with `lake build` in the demo project from
`toolchain.md`, or, for section 3.6, with `lake env lean` on a scratch file. `#print axioms` on
each final theorem printed only `[propext, Classical.choice, Quot.sound]`.

For more depth, Aeneas ships its own guides at the pinned commit, under `documentation/` and
`documentation/skills/` in the repo: `tactics-reference.md`, `proof-strategies.md`,
`aeneas-lean-core.instructions.md` and `aeneas-tactics-quickref.instructions.md`. They are also
under `.lake/packages/aeneas/` after `lake update`.

## 1. What the generated code looks like

The Rust source:

```rust
pub const MIN_FEE_CENTS: u64 = 30;

pub fn fee_cents(amount_cents: u64, rate_bps: u64) -> u64 {
    if amount_cents == 0 { 0 } else {
        let fee = amount_cents * rate_bps / 10_000;
        if fee < MIN_FEE_CENTS { MIN_FEE_CENTS } else { fee }
    }
}

pub fn count_below(xs: &[u32], threshold: u32) -> usize {
    let mut count = 0;
    let mut i = 0;
    while i < xs.len() {
        if xs[i] < threshold { count += 1; }
        i += 1;
    }
    count
}

pub struct LineItem { pub unit_price_cents: u32, pub quantity: u32 }

pub fn line_total(item: &LineItem) -> u64 {
    item.unit_price_cents as u64 * item.quantity as u64
}
```

The output of `aeneas -backend lean -loops-to-rec`, in `Generated/DemoCore.lean`, with doc
comments trimmed:

```lean
module
public import Aeneas
@[expose] public section
open Aeneas Aeneas.Std Result ControlFlow Error
-- set_option linter... / maxHeartbeats 1000000 / maxRecDepth 2048
namespace demo_core

@[global_simps, irreducible] def MIN_FEE_CENTS : Std.U64 := 30#u64

def fee_cents
  (amount_cents : Std.U64) (rate_bps : Std.U64) : Result Std.U64 := do
  if amount_cents = 0#u64
  then ok 0#u64
  else
    let i ← amount_cents * rate_bps
    let fee ← i / 10000#u64
    if fee < MIN_FEE_CENTS
    then ok MIN_FEE_CENTS
    else ok fee

@[rust_loop]
def count_below_loop
  (xs : Slice Std.U32) (threshold : Std.U32) (count : Std.Usize)
  (i : Std.Usize) :
  Result Std.Usize
  := do
  let i1 := Slice.len xs
  if i < i1
  then
    let i2 ← Slice.index_usize xs i
    let count1 ← if i2 < threshold
                   then count + 1#usize
                   else ok count
    let i3 ← i + 1#usize
    count_below_loop xs threshold count1 i3
  else ok count
partial_fixpoint

@[reducible]
def count_below
  (xs : Slice Std.U32) (threshold : Std.U32) : Result Std.Usize := do
  count_below_loop xs threshold 0#usize 0#usize

structure LineItem where
  unit_price_cents : Std.U32
  quantity : Std.U32

def line_total (item : LineItem) : Result Std.U64 := do
  let i ← lift (UScalar.cast .U64 item.unit_price_cents)
  let i1 ← lift (UScalar.cast .U64 item.quantity)
  i * i1

end demo_core
```

How to read it:

- **`Result α`.** Every function returns `Aeneas.Std.Result α`. In this version `Result` is an
  interaction tree (`ITree RustEffect α`), not an inductive type. `ok v`, `fail e` and `div` are
  functions, but `cases m` still splits into the cases `ret v`, `vis i k` and `div`. `#eval`
  prints `Aeneas.Std.Result.ok …` or `Aeneas.Std.Result.fail Aeneas.Std.Error.integerOverflow`.
- **Arithmetic is checked and monadic.** `let i ← a * b` fails on overflow
  (`#eval` shows `fail …integerOverflow`). `/` needs a non-zero divisor. `Slice.index_usize`
  fails out of bounds (`fail …arrayOutOfBounds`). Widening casts are total and wrapped in `lift`.
- **Scalars.** `Std.U32`, `Std.U64`, `Std.Usize` and the signed `I*` types. `x.val` is a `Nat`
  (an `Int` for signed types), `x.bv` is a `BitVec`, and literals look like `30#u64` or
  `0#usize`. Bounds are `U64.max`, `Usize.max` and so on.
- **Consts.** A const becomes an `irreducible` def, so solvers cannot see its value until you
  add a lemma (section 3.2).
- **Slices.** `&[u32]` becomes `Slice U32`, with `xs.val : List U32` and `xs.length`
  (= `xs.val.length`). `Slice.len xs : Usize` satisfies `(Slice.len xs).val = xs.length`.
- **Vec.** `Vec<u32>` becomes `alloc.vec.Vec U32`, with `alloc.vec.Vec.new`,
  `alloc.vec.Vec.len`, `alloc.vec.Vec.push` and `alloc.vec.Vec.index
  (core.slice.index.SliceIndexUsizeSlice U32) xs i`.
- **Structs.** A struct becomes a `structure`. A `&T` argument is passed by value
  (`line_total (item : LineItem)`). A `&mut self` method takes the value and returns the updated
  value: `Counter.bump (self : Counter) : Result Counter`.
- **Enums.** An enum becomes an `inductive`, and Rust `match` becomes Lean `match`. `Option`
  stays `Option`. `Result<T, E>` becomes `core.result.Result T E` with `.Ok`/`.Err`.
- **Loops, with `-loops-to-rec`.** Each loop becomes a recursive `<fn>_loop` over the loop
  state, defined by `partial_fixpoint`, and the function calls it with the initial state.
  `for i in 0..n` steps a `core.ops.range.Range Usize` with
  `core.iter.range.IteratorRange.next`. `for x in xs.iter()` steps a `core.slice.iter.Iter` with
  `core.slice.iter.IteratorSliceIter.next`. An early `return` inside a `while` loop translates
  fine.
- **Loops, without the flag** (the default). You get `@[rust_loop_body] def count_below_loop.body
  … : Result (ControlFlow (Usize × Usize) Usize)`, which returns `cont (count1, i3)` or
  `done count`, plus `count_below_loop … := loop (fun (count1, i1) => count_below_loop.body …)
  (count, i)`. Both forms are provable; section 3.6 shows the `loop` form. Aeneas's docs
  recommend `-loops-to-rec` for now, because the `loop` combinator has less proof automation.

## 2. Stating specs

**The Hoare-triple notation.** Run `open Aeneas` first; the generated header opens it too.

```lean
f args ⦃ v => P v ⦄        -- WP.spec (f args) (fun v => P v)
```

It means: `f args` returns `ok v` (it neither fails nor diverges) and `P v` holds. That is total
correctness. For tuple results, write `⦃ x y => … ⦄`.

**Relating generated code to Lean-native types:**
- Scalars go through `.val`: `v.val = Spec.feeCents amount.val rate.val`.
- A slice becomes a `List Nat` with `xs.val.map (·.val)`.
- Struct fields work the same way: `item.quantity.val`.
- Write preconditions as hypotheses over `.val` and the type bounds, as in
  `amount.val * rate.val ≤ U64.max`.

**Layering.** `Spec/` imports `Generated/` and holds the executable models plus the statements,
each a `def … : Prop` with no proofs. `Bridge/` imports `Spec/` and proves them. A split per unit
also builds with the same lakefile globs (`Spec.+` matches nested modules):
- `Spec/Fees/Defs.lean`: models only, no `Generated` import, `#eval` works;
- `Spec/Fees/Statements.lean`: imports `Spec.Fees.Defs` and `Generated.DemoCore`.

In statements, `= .ok r` resolves to `Result.ok`; `∃ r, demo_core.fee_cents a b = .ok r ∧ …`
typechecks.

**Signature stubs.** A Rust crate with the final signatures and `panic!()`, `todo!()` or
`unimplemented!()` bodies translates to `def fee_cents … : Result Std.U64 := do fail panic`. The
statements above typecheck against that stub unchanged, so the spec layer can be written and
frozen before the real port exists. Regenerate `Generated/` once the port is done.

`Spec/Pricing.lean`:

```lean
import Generated.DemoCore

open Aeneas Aeneas.Std Result

namespace Spec

/-- Reference model of the fee, over `Nat`. -/
def feeCents (amount rateBps : Nat) : Nat :=
  if amount = 0 then 0 else max 30 (amount * rateBps / 10000)

#eval feeCents 100 250     -- 30
#eval feeCents 100000 250  -- 2500

/-- If `amount * rate` fits in a `u64`, the Rust function returns `ok v`
with `v` equal to the reference model. -/
def FeeCentsCorrect : Prop :=
  ∀ (amount rate : U64), amount.val * rate.val ≤ U64.max →
    ∃ v, demo_core.fee_cents amount rate = ok v ∧ v.val = feeCents amount.val rate.val

/-- `line_total` never fails (u32 * u32 fits in u64) and multiplies exactly. -/
def LineTotalCorrect : Prop :=
  ∀ item : demo_core.LineItem,
    demo_core.line_total item ⦃ v => v.val = item.unit_price_cents.val * item.quantity.val ⦄

end Spec
```

`Spec/Counting.lean`:

```lean
import Generated.DemoCore

open Aeneas Aeneas.Std Result

namespace Spec

/-- Reference model: how many elements of `l` are below `t`. -/
def countBelow (l : List Nat) (t : Nat) : Nat :=
  (l.filter (· < t)).length

#eval countBelow [1, 5, 3, 9] 4  -- 2

/-- The Rust function never fails and agrees with the model on the slice contents. -/
def CountBelowCorrect : Prop :=
  ∀ (xs : Slice U32) (t : U32),
    demo_core.count_below xs t ⦃ c => c.val = countBelow (xs.val.map (·.val)) t.val ⦄

end Spec
```

## 3. Proof patterns

All of these come from `Bridge/Pricing.lean` and `Bridge/Counting.lean`, which open with
`import Spec.Pricing` (or `Spec.Counting`), `open Aeneas Aeneas.Std Result` and `namespace
Bridge`.

### 3.1 Arithmetic and `if`: `unfold` + `step*`, then close the leftovers

```lean
@[step]
theorem fee_cents_spec (amount rate : U64) (h : amount.val * rate.val ≤ U64.max) :
    demo_core.fee_cents amount rate ⦃ v => v.val = Spec.feeCents amount.val rate.val ⦄ := by
  unfold demo_core.fee_cents Spec.feeCents
  step*
  · simp_scalar
  · simp_scalar
```

`step*` handles most of the proof:
- It splits the `if`s.
- It applies the library's `@[step]` specs for `*` (`U64.mul_spec`, whose precondition comes
  from `h`) and `/` (`U64.div_spec`).
- It introduces `i_post : ↑i = ↑amount * ↑rate` and `fee_post : ↑fee = ↑i / 10000`.
- It closes the `amount = 0` branch.

Two goals remain, of the form `↑MIN_FEE_CENTS = if ↑amount = 0 then 0 else max 30 (…)`, and
`simp_scalar` closes each. Use one `·` block per goal, not `<;>` or `all_goals`. `step*?` prints
the expanded script, `spec_split` / `let* ⟨ i, i_post ⟩ ← U64.mul_spec` / …, if you need to see
which spec was applied where.

### 3.2 Rust consts: give the solvers their value

```lean
/-- Rust consts are `irreducible` in the generated code: give the solvers their value. -/
@[simp, scalar_tac_simps, agrind =, grind =]
theorem MIN_FEE_CENTS_val : demo_core.MIN_FEE_CENTS.val = 30 := by
  simp [demo_core.MIN_FEE_CENTS]
```

`by decide` fails here with "failed to reduce", because the def is irreducible.

### 3.3 From `⦃ ⦄` to `= ok v`

```lean
/-- `m ⦃ v => p v ⦄` means `m` returns `ok v` for some `v` with `p v`. -/
theorem exists_ok_of_spec {α} {m : Result α} {p : α → Prop} (h : m ⦃ v => p v ⦄) :
    ∃ v, m = ok v ∧ p v := by
  cases m with
  | ret v => exact ⟨v, rfl, by simpa using h⟩
  | vis i k => simp at h
  | div => simp at h

theorem fee_cents_correct : Spec.FeeCentsCorrect := by
  intro amount rate h
  exact exists_ok_of_spec (fee_cents_spec amount rate h)
```

Prefer `⦃ ⦄` specs tagged `@[step]`, because callers' proofs reuse them through `step`. Derive
the `= ok v` form only where a statement needs it.

### 3.4 No precondition: `step*` alone

```lean
@[step]
theorem line_total_spec (item : demo_core.LineItem) :
    demo_core.line_total item ⦃ v => v.val = item.unit_price_cents.val * item.quantity.val ⦄ := by
  unfold demo_core.line_total
  step*

theorem line_total_correct : Spec.LineTotalCorrect := line_total_spec
```

Here `step*` discharges the cast specs and the non-linear bound `(2^32-1)^2 ≤ U64.max` by
itself.

### 3.5 Loops: a generalized `@[step]` spec for `*_loop`, proved by well-founded recursion

Prove the `_loop` function separately, generalized over the loop state:
- the invariant goes into the preconditions (`i ≤ len`, plus `count ≤ i`, which rules out
  overflow of `count + 1`);
- the postcondition describes the remaining work (`count +` the model on the suffix
  `drop i`).

Tag the spec `@[step]` so that `step*` uses it both at the recursive call (that is the induction
hypothesis) and at the call site.

```lean
/-- Peeling one element off the model, used for the loop step. -/
theorem countBelow_drop (l : List Nat) (t i : Nat) (h : i < l.length) :
    Spec.countBelow (l.drop i) t =
      (if l[i] < t then 1 else 0) + Spec.countBelow (l.drop (i + 1)) t := by
  unfold Spec.countBelow
  rw [List.drop_eq_getElem_cons h, List.filter_cons]
  split <;> simp_all [Nat.add_comm]

/-- Loop spec: from position `i`, the loop adds the count of the remaining suffix.
The precondition `count ≤ i` rules out overflow of `count + 1`. -/
@[step]
theorem count_below_loop_spec (xs : Slice U32) (t : U32) (count i : Usize)
    (hi : i.val ≤ xs.length) (hc : count.val ≤ i.val) :
    demo_core.count_below_loop xs t count i ⦃ c =>
      c.val = count.val + Spec.countBelow ((xs.val.map (·.val)).drop i.val) t.val ⦄ := by
  unfold demo_core.count_below_loop
  step*
  · have hlt : i.val < xs.length := by scalar_tac
    rw [countBelow_drop _ _ i.val (by simpa using hlt)]
    split
    · step*
      simp_all
      agrind
    · step*
      simp_all
  · have hlen : i.val = xs.length := by scalar_tac
    simp [Spec.countBelow, hlen]
termination_by xs.length - i.val
decreasing_by all_goals scalar_decr_tac

theorem count_below_correct : Spec.CountBelowCorrect := by
  intro xs t
  unfold demo_core.count_below
  step*
  simpa using c_post
```

How the proof runs:

1. After `unfold`, `step*` splits on `i < len` and steps `Slice.index_usize`. It then stops in
   front of `let count1 ← if i2 < threshold then … else …`, an `if` in bind position.
2. `split` on that `if`, then `step*` in each branch. It steps `count + 1`, whose overflow bound
   comes from `hc` and `i < len ≤ Usize.max`, then `i + 1`, then the recursive call through
   `count_below_loop_spec` itself. That last step leaves a hypothesis `c_post` about the suffix
   `drop i3`.
3. The model lemma `countBelow_drop` rewrites `drop i` into "head + `drop (i+1)`". `simp_all`
   then closes the branch, with `agrind` for the arithmetic.
4. In the exit branch (`¬ i < len`), `i = length`, so the suffix is empty.

Termination uses the theorem's own `termination_by` (the measure is the number of elements
left). The proof recurses in two branches, so there are two decreasing goals: use
`decreasing_by all_goals scalar_decr_tac`.

### 3.6 The same loop under the default translation (`loop` combinator)

Without `-loops-to-rec`, `unfold count_below_loop` exposes `loop body (count, i)`. Apply
`loop.spec_decr_nat` and pass the measure and the invariant explicitly. No `termination_by` is
needed. This proof was checked in a scratch file that held the default-translation output and
local copies of `countBelow` and `countBelow_drop`, so the names appear without a namespace.

```lean
@[step]
theorem count_below_loop_spec (xs : Slice U32) (t : U32) (count i : Usize)
    (hi : i.val ≤ xs.length) (hc : count.val ≤ i.val) :
    count_below_loop xs t count i ⦃ c =>
      c.val = count.val + countBelow ((xs.val.map (·.val)).drop i.val) t.val ⦄ := by
  unfold count_below_loop
  apply loop.spec_decr_nat
    (measure := fun (_, i) => xs.length - i.val)
    (inv := fun (count', i') => i'.val ≤ xs.length ∧ count'.val ≤ i'.val ∧
      count'.val + countBelow ((xs.val.map (·.val)).drop i'.val) t.val =
        count.val + countBelow ((xs.val.map (·.val)).drop i.val) t.val)
  · rintro ⟨count', i'⟩ ⟨hi', hc', hsum⟩
    unfold count_below_loop.body
    step*
    · have hlt : i'.val < xs.length := by scalar_tac
      rw [countBelow_drop _ _ i'.val (by simpa using hlt)] at hsum
      split
      · step*
        split_conjs
        · scalar_tac
        · scalar_tac
        · simp_all
          agrind
        · scalar_tac
      · step*
        split_conjs
        · scalar_tac
        · scalar_tac
        · simp_all
          agrind
        · scalar_tac
    · have hlen : i'.val = xs.length := by scalar_tac
      simp_all [countBelow]
  · simp [hi, hc]
```

`loop.spec_decr_nat` (in `Aeneas/Std/WP.lean`) needs two things. For every state satisfying
`inv`, the body must return either `done y` with `post y`, or `cont x'` with `inv x'` and a
strictly smaller `measure x'`. And the initial state must satisfy `inv`. The caller proof is the
same as in 3.5: `unfold count_below; step*; simpa using c_post`.

### 3.7 Checking the result

```lean
#print axioms Bridge.count_below_correct  -- [propext, Classical.choice, Quot.sound]
```

Any `sorryAx`, axioms coming from unmodelled std functions, or the auxiliary axiom that
`native_decide` adds, means the proof is not done. `lp spec axioms` checks every Bridge theorem
this way.

## 4. Errors met and their fixes

| Symptom | Cause | Fix |
|---|---|---|
| `split` fails right after `unfold` ("Could not split an if") | the body starts with `let i1 := Slice.len xs` | call `step*` first; it splits the `if` |
| `step*` stops at `let x ← if c then a else b` | `if` in bind position | `split`, then `step*` in each branch |
| `unsolved goals … ⊢ xs.length - ↑i3 < xs.length - ↑i` | `decreasing_by scalar_decr_tac` closes only the first of several decreasing goals | `decreasing_by all_goals scalar_decr_tac` |
| warning "unused termination hints, function is not recursive" | `step*` never reached the recursive call (stuck earlier) | fix the earlier goals; the hint then gets used |
| `agrind` fails on `… = if ↑amount = 0 then 0 else max 30 (…)` | `if`/`max` in the goal | `simp_scalar` (or a `have`, then `simp only [h, ↓reduceIte]`, then `scalar_tac`) |
| `decide` "failed to reduce" on a const | Rust consts are `irreducible` | `simp [CONST]` and tag the lemma `@[simp, scalar_tac_simps, agrind =, grind =]` |
| a `rw [List.drop_eq_getElem_cons h]` is undone | the simp lemma folds `l[i] :: l.drop (i+1)` back into `l.drop i` | unfold the model, `rw [List.drop_eq_getElem_cons h, List.filter_cons]`, then `split <;> simp_all` |
| the generated module is called `Again.lean` | Aeneas names the file after the `.llbc` | `--dest-file <crate_name>.llbc` |

Aeneas's own docs ban `omega`, `linarith` and `nlinarith`, because they know nothing about
scalar bounds. Use `scalar_tac`, `agrind` or `simp_scalar` instead. They also advise one `·`
block per goal instead of `<;>` or `all_goals` after `step*`, which keeps proofs incremental.

## 5. Limits of the supported Rust subset (pinned versions)

**Aeneas** (README at `c5d8af8`) handles a subset of safe Rust:
- **Loops.** No `return` inside nested loops, and no `break`/`continue` to an outer loop.
- **Mutable references and generics.** No generic type instantiated with a mutable reference.
  That includes `Self` through a trait impl, as in `id(&mut x)` with `fn id<T>(x: T) -> T`.
- **No unsafe code and no concurrency.** These are planned for later, through separation logic.
- **External definitions.** A std item without a Lean model becomes an `axiom`, and the file
  becomes `noncomputable`. `-split-files` writes `FunsExternal_Template.lean`; provide the models
  in `FunsExternal.lean` (see "Split files" in `toolchain.md`).

**Charon** (`docs/limitations.md` and issue #142 at `a38ba76`) is beta software with planned
breaking changes:
- `async`, `CoerceUnsized`, contract annotations, default field values and unsafe fields are
  unsupported.
- `dyn Trait`, GATs, RPITIT, string constants, `vec![]` and unsafe code are supported by
  Charon, but not necessarily by Aeneas.
- Charon does not keep lifetimes for captured closure variables or precise higher-ranked
  lifetimes. It also cannot do trait solving on its output.

**Probe crate**, run through `charon cargo --preset=aeneas` and `aeneas -loops-to-rec`. The Lean
output compiled in all cases:

| Rust | Result |
|---|---|
| `enum` with data + `match` | `inductive` + `match` |
| `checked_add` / `saturating_sub` | `U64.checked_add` (returns `Option`) / `core.num.U32.saturating_sub` |
| `for i in 0..xs.len()` | recursive loop over `core.ops.range.Range Usize` |
| `for x in xs.iter()` | recursive loop over `core.slice.iter.Iter` |
| `while` + early `return Some(i)` | recursive loop returning `Option Usize` |
| `Vec::new()` + `push` | `alloc.vec.Vec.new` / `alloc.vec.Vec.push` |
| `&mut self` method | returns the updated struct |
| `Result<u32, u32>` + `match` | `core.result.Result` + `match` |
| `&'static str` | `Str` via `toStr "…"` |
| `xs.iter().filter(\|x\| …).count()` | warns: no model for `Iterator::filter`/`count`; becomes `axiom`s (not provable) |
| `f64` arithmetic (`x / 2.0`) | error "Improperly typed constant value"; the body becomes `sorry` |

When porting host logic into `core`, prefer:
- integers in minor units (cents) over floats;
- `while` or `for … in 0..n` loops with indexing over iterator adapters and closures;
- plain structs and enums, `Option` and `Result`.
