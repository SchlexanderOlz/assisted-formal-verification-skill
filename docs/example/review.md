# Verification review — run 20261202-202218

Units: cancellationFee. Steps run: 0–14.
Outcomes: both 3, bug 2, candidate 1, only_current 6, superseded 3.
Items that need you: **3**. Open items: 0. `sorry` in checked proofs: 0.
Proof check by Lean (`#print axioms`): every proof rests only on Lean's three standard axioms (propext, Classical.choice, Quot.sound): no `sorry`, no added axiom, no `native_decide`.
Review mode: focused (you are asked only where a source and the code disagree; 5 undocumented behaviours are kept as the code does them and listed at the end of the decisions; run with `--careful` to confirm each one).

## Your next steps

1. **Fix 1 bug: the code contradicts what your sources say.** Where: review.md, “bug!”. Fix the code; the proven statement already says what is intended. If the code is right and the source is outdated, answer `<unit>:<id> keep` instead.
   - `cancellationFee:O4` When Valid inputs, lead = appointmentStartMin - cancelledAtMin.: The fee is 0 exactly when lead ≥ 1440. At lead = 1440 (exactly 24 h before) it is free. At lead = 1439 it is not free; it is 50 % of the price. Counterexample: `{"pure_input": {"priceCents": 1, "appointmentStartMin": 29404200, "cancelledAtMin": 29402760}, "host_output": 1, "expected": 0}`. Same cause breaks 1 more rule(s).
2. **Answer 1 question: choices no source makes for you.** Where: review.md, “Needs your decision”. For each: keep (the code is right) or change: <what it should do>.
   - `cancellationFee:O5` rounding of the 50 % fee for an odd price in cents: the code does rounds the half cent up: (price + 1) div 2; an independent reading of the sources assumed not stated by any source (floor, ceil or half-up). Keep the code's way or change it?
3. **Correct 1 outdated source: two of your sources disagree.** Where: review.md, “Conflicting sources”. Edit the older one so both say the same; the next run reads the corrected rule.
   - cancellationFee: The docstring says 50 % applies within 48 hours. The decision of 2026-03-01 replaces the 48-hour rule with 24 hours, and the old rule is void. (code/src/booking/fees.ts (docstring), intent/vault/decisions/2026-03-01-cancellation-policy.md)
4. **Read what the proofs guarantee: 2 sentences.** Where: verification/PROOFS.md (all statements by section), or review.md, “What is proven”. Check each says what you want. If one doesn't, say which and what it should say; the statement's comment has the full text and what it does not cover.
   - cancellationFee `cancellation_fee_full_spec`: Cancelling a day or more ahead is free, two hours or more costs half, and later costs full price. (tied to a question above)
   - cancellationFee `cancellation_fee_free_from_24_hours`: Cancelling at least 24 hours before the booking starts is always free, whatever the price. (tied to a question above)
5. **Review the changes and commit them on a branch, then open a pull request (nothing was committed or pushed in this run)** Where: working tree of this repository (branch master): src/booking/fees.ts, src/core/index.ts, test/lean-proof/, verification/, .github/workflows/lean-proof.yml, package.json. git switch -c lean-proof/cancellation-fee, git add the listed paths, commit, push and open the PR; keep node_modules and .lean-proof/runs out
6. **Build the native binding wherever the app is tested or deployed: cancellationFee now runs the verified Rust core, so npm test and production need verification/bindings built** Where: CI that runs npm test, the deploy pipeline, developer machines. install a Rust toolchain, then: cd verification/bindings && npm install && npm run build (produces booking-bindings.<platform>.node); add this step before npm test
7. **Decide whether customers who cancelled exactly 24 hours before since 2026-03-01 were overcharged 50 % and should get a refund** Where: payment records of cancellations with cancelledAt = start - 24:00 since 2026-03-01. query cancellations whose cancellation time is exactly 24 hours before the start with a fee > 0; the AGB § 5 (1) says these are free
8. **Answer: is the cancellation fee based on the list price or on the loyalty-discounted price? cancelBooking passes service.priceCents (the list price); no source says which** Where: src/routes/cancel.ts, vault/decisions/. record the answer as a decision in vault/decisions/; the next run checks the caller against it
9. **Make the lean-proof / proofs check required for pull requests into main** Where: GitHub repository settings, branch protection of main (workflow .github/workflows/lean-proof.yml). after the PR with the workflow is merged, add the check lean-proof / proofs as a required status check

To answer, reply with one line per item, e.g. `cancellationFee:O4 keep` or `cancellationFee:O4 change: <what it should do>`. Each answer is saved as a dated decision of yours in `verification/decisions/` and read by every later run, so nothing is asked twice.

## What is proven, in plain words

Each line is the frozen Lean statement as an agent that saw only the statement explains it. *Proof* says whether Lean checked it; *Content* says where the guarantee comes from and whether you need to look at it; *Not covered* is where the guarantee ends.

**cancellationFee** (assumes: inputs are within the ranges of signature.md (validInput); both moments are salon wall-clock epoch minutes computed by the entry function)

- **Full spec:** For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns a fee without failing, and the fee is: 0 when the cancellation is 24 hours (1440 minutes) or more before the start (exactly 24 hours is free); half the price, an odd half cent rounded up, when it is at least 2 hours (120 minutes) but less than 24 hours before; the full price when it is less than 2 hours before, at the start or after it. Not covered: parsing of the date-time strings and DST (host), inputs outside the ranges (the binding rejects them), how the fee is charged.  
  **TL;DR:** Cancelling a day or more ahead is free, two hours or more costs half, and later costs full price.  
  Proof: *proven*. Content: **needs your review** (fixes a bug! the sources show, O13). `cancellation_fee_full_spec`  
  Not covered: parsing of the date-time strings and DST (host / API boundary); the already-cancelled check in cancelBooking; which price (list or discounted) the caller passes
- For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns a result: no overflow, no panic. It says nothing about the amount. Not covered: inputs outside the ranges.  
  **TL;DR:** The cancellation fee calculation never errors out for prices and times within the allowed ranges.  
  Proof: *proven*. Content: code and sources agree (O3). `cancellation_fee_no_failure`  
  Not covered: inputs outside validInput (the binding rejects them)
- For valid inputs where the cancellation is at least 1440 minutes (24 hours) before the start, exactly 24 hours included, the fee is 0, whatever the price. Not covered: the fee for later cancellations, inputs outside the ranges.  
  **TL;DR:** Cancelling at least 24 hours before the booking starts is always free, whatever the price.  
  Proof: *proven*. Content: **needs your review** (fixes a bug! the sources show, O4). `cancellation_fee_free_from_24_hours`  
  Not covered: parsing of the date-time strings and DST (host)
- For valid inputs where the cancellation is less than 120 minutes before the start (119 minutes, at the start and after it included; exactly 120 excluded), the fee is the full price. Not covered: earlier cancellations, inputs outside the ranges.  
  **TL;DR:** Cancelling less than two hours before the start, or later, always costs the full price.  
  Proof: *proven*. Content: code and sources agree (O1). `cancellation_fee_full_price_under_2_hours`
- For valid inputs where the cancellation is at the start or later (a no-show), the fee is the full price. Not covered: cancellations before the start, whether the customer actually showed up (not an input), inputs outside the ranges.  
  **TL;DR:** Cancelling at or after the start time always costs the customer the full price.  
  Proof: *proven*. Content: code and sources agree (O2). `cancellation_fee_full_price_at_or_after_start`  
  Not covered: whether the customer actually showed up (not an input)
- For valid inputs where the cancellation is at least 120 minutes but less than 1440 minutes before the start, the fee is half the price within half a cent (twice the fee differs from the price by at most one cent). Not covered: which way an odd price is rounded (see half_rounds_up), other time windows.  
  **TL;DR:** When cancelling between two hours and a day before the start, the fee is about half the price.  
  Proof: *proven*. Content: from the sources, the code already does it (O14). `cancellation_fee_half_band`  
  Not covered: the exact rounding direction (see half_rounds_up)
- For valid inputs where the cancellation is 120 to 1439 minutes before the start (both included), the fee is half the price with an odd half cent rounded up (price div 2 plus price mod 2). This is current behaviour no source states (open question to the owner). Not covered: other time windows.  
  **TL;DR:** For cancellations made 2 to just under 24 hours ahead, the fee is half the price, rounded up.  
  Proof: *proven*. Content: kept as the code does it (the code's behaviour, no source says so, O8). `cancellation_fee_half_rounds_up`  
  Not covered: whether rounding up is intended (open question O5)
- For a valid price and start and two valid cancellation moments, the earlier one no later than the second, both calls succeed, the fee of the earlier cancellation is at most the price, and it is at most the fee of the later cancellation: cancelling later never costs less. Not covered: inputs outside the ranges.  
  **TL;DR:** For valid inputs, the cancellation fee never exceeds the price and never decreases as cancellation gets later.  
  Proof: *proven*. Content: kept as the code does it (the code's behaviour, no source says so, O11). `cancellation_fee_at_most_price_and_monotone`
- For a valid price and two valid pairs of start and cancellation moments with the same gap between them, the function gives the same result for both: the fee depends only on the price and the time between cancellation and start. Not covered: inputs outside the ranges.  
  **TL;DR:** The cancellation fee depends only on the price and the time between booking start and cancellation.  
  Proof: *proven*. Content: kept as the code does it (the code's behaviour, no source says so, O12). `cancellation_fee_depends_only_on_lead`

## Summary (cancellationFee, section Booking)

**One bug found and fixed: cancelling exactly 24 hours before the appointment cost 50 % instead
of being free.** The cancellation policy of 2026-03-01 (vault/decisions/2026-03-01-cancellation-policy.md,
the same in AGB § 5 (1), docs/booking-rules.md, the FAQ and the booking page) says cancelling is
"free of charge up to 24 hours before the appointment" and costs 50 % only "less than 24 hours
before". The code put the 24-hour mark itself into the 50 % band (`minutesBefore <= 24 * 60`).
Example: a 40 € appointment on 2026-12-10 at 14:00, cancelled on 2026-12-09 at 14:00, was charged
20 €; it is now free. Reproduced on the original code: `cancellationFee(1, "2025-11-27T14:00",
"2025-11-26T14:00")` returned 1 cent instead of 0. Only that one minute changes: in the comparison
of 2075 inputs, all 53 differences between the old code and the verified core are at exactly
24 hours before. The two bug outcomes (O4 and O13) are this same defect, seen once by the
boundary rule and once by the full rule.

**What is proven** (9 of 9 statements, Lean, checked by `lp spec axioms`): the full rule above
(free from 24 hours before, half the price from 2 hours to less than 24 hours before, the full
price less than 2 hours before, at or after the start), that it never fails for valid inputs,
that the fee is never more than the price and never drops when cancelling later, and that it
depends only on the price and the time between cancellation and start. Proven for the Rust
core with prices up to 10^12 cents and times within ±10^10 minutes; the binding rejects
everything else (12 of 12 out-of-range calls threw). Not covered: parsing the date-time
strings, DST (handled at the API boundary), the "already cancelled → no fee" check in
`cancelBooking`, and which price the caller passes in.

**One question for you (O5):** how should 50 % of an odd price be rounded? No source says. The
code rounds the half cent up (40.01 € → 20.01 €), and the proofs keep that until you decide.
Answer `cancellationFee:O5 keep` or `cancellationFee:O5 change: round down`. The other
5 behaviours no source confirms (fee at most the price and never cheaper when cancelling later,
only the time difference matters, and three wordings of the round-up rule) are kept as the code
does them and are only listed below.

**Also outdated:** the docstring of `cancellationFee` still described the void 48-hour rule; it
now states the 24-hour rule of 2026-03-01.

**What changed in the repository** (working tree, branch master, nothing committed):
- `src/booking/fees.ts`: date-time parsing stays in `cancellationFee`; the rule moved into
  `computeCancellationFee`, which now calls the verified Rust core; docstring updated.
- `src/core/index.ts` (new): the only importer of the native binding.
- `verification/`: Rust core `core/`, napi binding `bindings/`, Lean project `lean/`
  (Spec, Generated, Bridge), `PROOFS.md`, `lean-proof.toml`, toolchain pins and `lp`.
- `test/lean-proof/`: 14 property tests (seed 20261202) and their generators; your own tests
  ran unchanged and pass (npm test 27/27, tsc clean).
- `.github/workflows/lean-proof.yml` (proof CI), `.gitignore` (node_modules, .lean-proof run
  files), `package.json`: dev dependencies fast-check and Stryker.
- **Deployment change:** `npm test` and the running app now need the native binding built
  (`cd verification/bindings && npm install && npm run build`, needs a Rust toolchain). The proof
  workflow does not build it; your test/deploy pipeline must.

**Not run / limits:** no step skipped (all of 0–14 ran). Step S was not needed (the unit was
given). No notes or wiki connector was available, so only the repository's sources were used.
Mutation score 1.0 (10 killed, 5 timeouts, 0 survivors). Agent 2 also asked whether the fee
should be based on the list price or the loyalty-discounted price; that is outside this
function and is in your next steps.

## Sources of truth

Connectors: none available in this session.

| Source | From | Files | Newest date | Why |
|---|---|---|---|---|
| `docs` (named by you) | repo: docs | 2 | 2026-03-02 | named by the owner: product rules and FAQ |
| `decisions-vault` (named by you) | repo: vault/decisions | 6 | 2026-05-10 | named by the owner: dated product decisions |
| `rules` (named by you) | repo: rules | 1 | none found | named by the owner: engineering rules (time format, cents, half-open intervals) |
| `legal` (named by you) | repo: legal | 1 | none found | named by the owner: terms (AGB) incl. cancellation section |
| `site` (named by you) | repo: site | 1 | none found | named by the owner: snapshot of the public booking page |

Not used:

- `README.md`: module overview only, no business rules

## Needs your decision

### bug! — the code contradicts the intended behaviour (1)

Each has a concrete counterexample. The frozen statement describes the intended behaviour and is proven after the fix (the Rust port implements it).

- **cancellationFee** `O4` — When Valid inputs, lead = appointmentStartMin - cancelledAtMin.: The fee is 0 exactly when lead ≥ 1440. At lead = 1440 (exactly 24 h before) it is free. At lead = 1439 it is not free; it is 50 % of the price.  
  Same counterexample, also breaks: When 0 ≤ priceCents ≤ 10^12; appointmentStartMin and cancelledAtMin are integers in [-10^10, 10^10], in any order. Let lead = appointmentStartMin - cancelledAtMin, in minutes.: computeCancellationFee returns an integer number of cents. If lead ≥ 1440, the fee is 0. If 120 ≤ lead < 1440, the fee is 50 % of priceCents. If lead < 120 (this includes lead ≤ 0, i.e. cancelling at or after the start, or not showing up), the fee is priceCents (100 %). Rounding of the 50 % fee when priceCents is odd is unspecified by the sources.  
  Sources: intent/legal/agb.md; intent/vault/decisions/2026-03-01-cancellation-policy.md (2026-03-01); code/src/booking/fees.ts:30; test is free three days ahead  
  Counterexample: `{"pure_input": {"priceCents": 1, "appointmentStartMin": 29404200, "cancelledAtMin": 29402760}, "host_output": 1, "expected": 0}`  
  Reproduce: `{"function": "cancellationFee", "module": "src/booking/fees.ts", "args": [1, "2025-11-27T14:00", "2025-11-26T14:00"]}`  
  Note: intended card I2 is stronger than C4 and the host violates it

### Open questions — choices no source makes (1)

The code does one thing, an independent reading of your sources assumed another, and no source decides. The proofs keep what the code does until you answer: keep, or change: <what it should do>.

- **cancellationFee** `O5` — rounding of the 50 % fee for an odd price in cents: the code does rounds the half cent up: (price + 1) div 2; an independent reading of the sources assumed not stated by any source (floor, ceil or half-up). Keep the code's way or change it?  
  Sources: code/src/booking/fees.ts:21-31; test is free three days ahead; test costs half the price the evening before; test costs the full price one hour before; test costs the full price after the appointment started; intent/vault/decisions/2026-03-01-cancellation-policy.md (2026-03-01)  
  Note: no source decides this, and the code differs from what an independent reading of the sources assumed; the proofs keep what the code does until the owner decides (ADR-0001 rule 29)

### Unknown — can't be tested or decided (0)

Either a rule from the sources that can't be checked against this function (decide whether it holds elsewhere or should be added), or a rule Agent 2 inferred without a source that the code doesn't follow (the counterexample shows the difference; decide whether it should hold).


### Conflicting sources (1)

Sources that disagree with each other. Fix the stale one so the next run reads the same rule everywhere.

- **cancellationFee** — The docstring says 50 % applies within 48 hours. The decision of 2026-03-01 replaces the 48-hour rule with 24 hours, and the old rule is void. Sources: code/src/booking/fees.ts (docstring), intent/vault/decisions/2026-03-01-cancellation-policy.md. Newer: intent/vault/decisions/2026-03-01-cancellation-policy.md (newer explicit decision; the docs, AGB, FAQ and site agree)..

### Open items — unproven statements (0)

Outside the required build. Decide: fix the statement, fix the port, or give more budget. An open full spec blocks the switch-over.


### Unexplained differences old host vs Rust (0)


### Kept as the code does it (5)

No source says otherwise, so the proofs keep the current behaviour. Nothing to do; skim for anything that surprises you, or run with `--careful` to confirm each one.

- **cancellationFee** (current behaviour) — when 120 <= lead <= 1439 (lead = appointmentStartMin - cancelledAtMin): the fee is (priceCents + 1) div 2
- **cancellationFee** (current behaviour) — when 120 <= lead <= 1439: the fee is priceCents div 2 + priceCents mod 2 (half, odd prices rounded up)
- **cancellationFee** (current behaviour) — When Any valid input: 0 ≤ result ≤ priceCents, and the result is one of {priceCents, (p+1)/2, 0}. It is an integer, because Math.round returns an integer. For a fixed p, the result never decreases as the cancellation moves later (d decreases) except at p = 0.
- **cancellationFee** (current behaviour) — When Any valid input: The result depends only on d = appointmentStartMin - cancelledAtMin and on priceCents. Shifting both moments by the same amount does not change it.
- **cancellationFee** (Agent 2 filled this in without a source) — When Valid inputs with 120 ≤ lead < 1440.: Rounding of 50 % for odd priceCents is unspecified.

<details><summary>Open questions Agent 2 noted while reading the sources (3)</summary>

- **cancellationFee** — How is 50 % of an odd priceCents rounded (floor, ceil or half up)? The sources only specify half-up rounding for loyalty discounts.
- **cancellationFee** — Is the fee based on the list price or the loyalty-discounted price? The call site passes service.priceCents.
- **cancellationFee** — Is a cancellation after the appointment start explicitly a no-show at 100 %? Only the docstring says so.

</details>

## Per unit

### cancellationFee (entry)

- Pure core: `src/booking/fees.ts:computeCancellationFee` (extracted in step 0, 1000 seeded inputs identical)
- Steps done: 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14
- Mutation score (full spec): 1.0 (threshold 0.8, 0 equivalent mutants excluded)
- Assumes / does not cover: Both moments are salon wall-clock times already converted to epoch minutes by the entry function (toEpochMinutes); DST is handled at the API boundary. Parsing of the date-time strings is not covered.; cancelBooking (src/routes/cancel.ts) charges 0 for an already cancelled booking without calling the fee function; that rule is not covered.; The price passed in is service.priceCents, a non-negative integer number of cents up to 10^12; whether it should be the list or the loyalty-discounted price is decided by the caller and not covered.; cancelBooking returns fee 0 for an already cancelled booking and does not call cancellationFee (src/routes/cancel.ts).; Parsing of the salon wall-clock strings into epoch minutes, and DST handling, happen at the API boundary (intent/rules/ENGINEERING.md, signature.md).; Applying the loyalty discount to the price is not done here; the function receives priceCents. Whether that price is discounted or the list price is the caller's concern, and the sources do not say.
- Agreed and frozen without your input: 4 statement(s)

#### `Spec.Booking.CancellationFee.cancellation_fee_full_spec` (full_functional) — proof: proven
For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns a fee without failing, and the fee is: 0 when the cancellation is 24 hours (1440 minutes) or more before the start (exactly 24 hours is free); half the price, an odd half cent rounded up, when it is at least 2 hours (120 minutes) but less than 24 hours before; the full price when it is less than 2 hours before, at the start or after it. Not covered: parsing of the date-time strings and DST (host), inputs outside the ranges (the binding rejects them), how the fee is charged.

**TL;DR:** Cancelling a day or more ahead is free, two hours or more costs half, and later costs full price.

  - Example: {"input": "p = 100, s = 1440, c = 0", "result": "0"}
  - Example: {"input": "p = 101, s = 1439, c = 0", "result": "51"}
  - Example: {"input": "p = 100, s = 119, c = 0", "result": "100"}
  - Example: {"input": "p = 100, s = 0, c = 5", "result": "100"}
  - Assumes: inputs are within the ranges of signature.md (validInput); both moments are salon wall-clock epoch minutes computed by the entry function
  - Does not cover: parsing of the date-time strings and DST (host / API boundary); the already-cancelled check in cancelBooking; which price (list or discounted) the caller passes

#### `Spec.Booking.CancellationFee.cancellation_fee_no_failure` (property) — proof: proven
For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns a result: no overflow, no panic. It says nothing about the amount. Not covered: inputs outside the ranges.

**TL;DR:** The cancellation fee calculation never errors out for prices and times within the allowed ranges.

  - Example: {"input": "p = 1,000,000,000,000, s = 10,000,000,000, c = -10,000,000,000", "result": "Covered. The function is claimed to return ok r."}
  - Example: {"input": "p = 0, s = 0, c = 0", "result": "Covered. The function is claimed to return ok r."}
  - Example: {"input": "p = 1,000,000,000,001, s = 0, c = 0", "result": "Not covered. The statement says nothing."}
  - Assumes: inputs are within the ranges of signature.md (validInput)
  - Does not cover: inputs outside validInput (the binding rejects them)

#### `Spec.Booking.CancellationFee.cancellation_fee_free_from_24_hours` (property) — proof: proven
For valid inputs where the cancellation is at least 1440 minutes (24 hours) before the start, exactly 24 hours included, the fee is 0, whatever the price. Not covered: the fee for later cancellations, inputs outside the ranges.

**TL;DR:** Cancelling at least 24 hours before the booking starts is always free, whatever the price.

  - Example: {"input": "p = 5000, s = 10000, c = 8560", "result": "Precondition holds, so the fee is claimed to be 0."}
  - Example: {"input": "p = 5000, s = 10000, c = 8561", "result": "The statement says nothing about the fee."}
  - Example: {"input": "p = 1000000000000, s = 10000000000, c = -10000000000", "result": "Fee is claimed to be 0, with no overflow or panic."}
  - Assumes: inputs are within the ranges of signature.md (validInput)
  - Does not cover: parsing of the date-time strings and DST (host)

#### `Spec.Booking.CancellationFee.cancellation_fee_full_price_under_2_hours` (property) — proof: proven
For valid inputs where the cancellation is less than 120 minutes before the start (119 minutes, at the start and after it included; exactly 120 excluded), the fee is the full price. Not covered: earlier cancellations, inputs outside the ranges.

**TL;DR:** Cancelling less than two hours before the start, or later, always costs the full price.

  - Example: {"input": "p = 5000, s = 1000, c = 881", "result": "Fee = 5000"}
  - Example: {"input": "p = 5000, s = 1000, c = 880", "result": "No claim made"}
  - Example: {"input": "p = 5000, s = 1000, c = 1500", "result": "Fee = 5000"}
  - Example: {"input": "p = 2,000,000,000,000, s = 100, c = 100", "result": "No claim made"}
  - Assumes: inputs are within the ranges of signature.md (validInput)

#### `Spec.Booking.CancellationFee.cancellation_fee_full_price_at_or_after_start` (property) — proof: proven
For valid inputs where the cancellation is at the start or later (a no-show), the fee is the full price. Not covered: cancellations before the start, whether the customer actually showed up (not an input), inputs outside the ranges.

**TL;DR:** Cancelling at or after the start time always costs the customer the full price.

  - Example: {"input": "p = 5000, s = 100, c = 100", "result": "The fee is 5000, which is the full price."}
  - Example: {"input": "p = 5000, s = 100, c = 99", "result": "The statement says nothing about this input."}
  - Example: {"input": "p = 1,000,000,000,000, s = -10,000,000,000, c = 10,000,000,000", "result": "The fee is 1,000,000,000,000, which is the full price."}
  - Assumes: inputs are within the ranges of signature.md (validInput)
  - Does not cover: whether the customer actually showed up (not an input)

#### `Spec.Booking.CancellationFee.cancellation_fee_half_band` (property) — proof: proven
For valid inputs where the cancellation is at least 120 minutes but less than 1440 minutes before the start, the fee is half the price within half a cent (twice the fee differs from the price by at most one cent). Not covered: which way an odd price is rounded (see half_rounds_up), other time windows.

**TL;DR:** When cancelling between two hours and a day before the start, the fee is about half the price.

  - Example: {"input": "p = 1000, s - c = 120 (lower edge, included)", "result": "The fee must be exactly 500."}
  - Example: {"input": "p = 999, s - c = 1439 (just below the upper edge, included)", "result": "The fee is 499 or 500."}
  - Example: {"input": "p = 1000, s - c = 1440 (upper edge)", "result": "The statement says nothing."}
  - Example: {"input": "p = 0, s - c = 500", "result": "The fee must be 0."}
  - Assumes: inputs are within the ranges of signature.md (validInput)
  - Does not cover: the exact rounding direction (see half_rounds_up)

#### `Spec.Booking.CancellationFee.cancellation_fee_half_rounds_up` (property) — proof: proven
For valid inputs where the cancellation is 120 to 1439 minutes before the start (both included), the fee is half the price with an odd half cent rounded up (price div 2 plus price mod 2). This is current behaviour no source states (open question to the owner). Not covered: other time windows.

**TL;DR:** For cancellations made 2 to just under 24 hours ahead, the fee is half the price, rounded up.

  - Example: {"input": "p = 1001, s = 1000, c = 880 (lead time 120, the lower boundary)", "result": "The fee is 501."}
  - Example: {"input": "p = 1000, s = 2000, c = 561 (lead time 1439, the upper boundary)", "result": "The fee is 500."}
  - Example: {"input": "p = 1000, s = 2000, c = 560 (lead time 1440, one above the upper boundary)", "result": "The statement makes no claim."}
  - Assumes: inputs are within the ranges of signature.md (validInput)
  - Does not cover: whether rounding up is intended (open question O5)

#### `Spec.Booking.CancellationFee.cancellation_fee_at_most_price_and_monotone` (property) — proof: proven
For a valid price and start and two valid cancellation moments, the earlier one no later than the second, both calls succeed, the fee of the earlier cancellation is at most the price, and it is at most the fee of the later cancellation: cancelling later never costs less. Not covered: inputs outside the ranges.

**TL;DR:** For valid inputs, the cancellation fee never exceeds the price and never decreases as cancellation gets later.

  - Example: {"input": "p = 1000000000000, s = 0, c = 10000000000, c' = 10000000000", "result": "Inside the statement's scope. Because c = c', both fees are equal, so r ≤ r' holds trivially. The claims that both calls return ok and r ≤ p apply."}
  - Example: {"input": "p = 1000000000001, s = 0, c = 0, c' = 1", "result": "Outside the statement's scope. The statement claims nothing."}
  - Example: {"input": "p = 100, s = 0, c = 10000000001, c' = 10000000002", "result": "Outside the statement's scope. The statement claims nothing."}
  - Assumes: inputs are within the ranges of signature.md (validInput)

#### `Spec.Booking.CancellationFee.cancellation_fee_depends_only_on_lead` (property) — proof: proven
For a valid price and two valid pairs of start and cancellation moments with the same gap between them, the function gives the same result for both: the fee depends only on the price and the time between cancellation and start. Not covered: inputs outside the ranges.

**TL;DR:** The cancellation fee depends only on the price and the time between booking start and cancellation.

  - Example: {"input": "p = 100, (s, c) = (1000, 500) and (s', c') = (2000, 1500)", "result": "The two fees must be equal."}
  - Example: {"input": "p = 100, (s, c) = (10000000000, 0) and (s', c') = (0, -10000000000)", "result": "The two fees must be equal."}
  - Example: {"input": "p = 100, (s, c) = (10000000001, 0) and (s', c') = (1, -10000000000)", "result": "The statement says nothing about this case."}
  - Assumes: inputs are within the ranges of signature.md (validInput)

## Metrics

| Metric | Value |
|---|---|
| agreement_rate | 0.4 |
| proof_rate | 1.0 |
| full_spec_coverage | 1.0 |
| sorry_count | 0 |
| open_items | 0 |
| mutation_score | {"cancellationFee": 1.0} |
| owner_review_load | {"cancellationFee": 3} |
