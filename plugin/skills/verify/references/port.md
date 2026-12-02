# Steps 10, 12, 13: port, scoped comparison, switch-over

## Step 10: the pure Rust core (`verification/core`)
- One crate, `#![forbid(unsafe_code)]`, no dependencies, no `std::io`/`std::time`/threads/async.
- Implements the **intended** behaviour: the agreed and current-only statements as-is, bug!
  statements fixed. Never reproduce a host bug.
- Stay inside the Aeneas subset (see `aeneas-proving.md` for the current limits): `while`
  loops with explicit indices instead of iterators and closures; no `break`/`continue` to an
  outer loop; slices and `Vec` are fine, `String` is not (text stays in the host); integer types
  sized for the valid ranges of `signature.md`; no trait objects.
- `Cargo.toml`: `[profile.release] overflow-checks = true`. A panic is an error of the host
  call, never a silent wrap.
- Unit tests in Rust are optional; the proofs and the scoped comparison are the checks.
- Keep the signatures exactly as fixed in step 1 (the statements name them).

## Bindings (`verification/bindings`) and the facade
- A separate napi-rs crate depends on the core and only converts types (JS numbers ↔ integers,
  arrays ↔ slices/`Vec`). No logic. Build per `toolchain.md`.
- **It rejects what the proofs don't cover.** Every number comes in as `f64` and becomes an
  integer only through a check (`int_in` in `toolchain.md`): finite, integral and inside the
  ranges of `signature.md` (exactly `validInput`), else an error. napi's own integer
  conversions never fail: they truncate 4000.7 to 4000 and read NaN as 0, and the core then
  runs, unproven, on an input nobody passed. Lists: check each element, and the length if
  `signature.md` bounds it.
- One host module (e.g. `src/core/index.ts`) is the only importer of the native binding; it
  exposes one function per pure core with the same TypeScript signature as the TS pure core.

## Step 12: scoped comparison (once, at the end of the port)
A temporary test compares the **old TS pure core** with the facade on seeded generated inputs
(same generators as step 5, ≥ 1000 inputs per function). Classify every difference:
- inside a bug! region (the counterexample class of a bug outcome) → intended difference;
- anything else → **unexplained difference** → list it for the owner. Do not change Rust to
  make it disappear unless the Rust port is wrong w.r.t. the frozen statement.
Then call the facade with inputs just outside the proven ranges: for every numeric input its
lowest valid value − 1 and highest + 1, NaN, and a fraction (e.g. 0.5); for a bounded list one
element too many. Every call must throw. Record the count as `"out_of_range": {"inputs": N,
"rejected": N}`; `lp unit set --port` refuses the record while the binding accepts any of them.
Record: `lp unit set <unit> --port '{"crate": "…", "function": "…", "scoped_comparison": {"inputs": 1000, "differences": 37}, "out_of_range": {"inputs": 14, "rejected": 14}, "intended_differences": ["O3: …"], "unexplained_differences": []}'`

## Step 13: switch-over
Only if the entry function's full functional spec is proven (not in open items).
1. The TS pure core's body becomes a call into the facade.
2. Run the host's test command **unchanged**. Tests that encoded a fixed bug fail now: that is
   an intended difference; list it in the review, never "fix" Rust to satisfy it.
3. Delete the old TS body (and helpers only it used). Rust is now the source of truth.
4. `lp unit set <unit> --switch-over '{"done": true, "details": "…"}'` or, when blocked,
   `'{"done": false, "blocked_by": ["<open item>"]}'`.
