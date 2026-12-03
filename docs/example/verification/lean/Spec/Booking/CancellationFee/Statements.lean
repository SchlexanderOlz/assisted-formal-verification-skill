import Spec.Booking.CancellationFee.Defs
import Generated.BookingCore

open Aeneas Aeneas.Std Result

namespace Spec.Booking.CancellationFee

/--
For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns
a fee without failing, and the fee is: 0 when the cancellation is 24 hours (1440 minutes) or more
before the start (exactly 24 hours is free); half the price, an odd half cent rounded up, when it is
at least 2 hours (120 minutes) but less than 24 hours before; the full price when it is less than 2
hours before, at the start or after it.

Not covered: parsing of the date-time strings and DST (host), inputs outside the ranges (the binding
             rejects them), how the fee is charged.

TL;DR: Cancelling a day or more ahead is free, two hours or more costs half, and later costs full
price.

spec-hash: 50095f64a061
-/
def cancellation_fee_full_spec : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    ∃ r, booking_core.fees.cancellation_fee p s c = ok r ∧
      r.val = cancellationFee p.val s.val c.val

/--
For every price up to 10^12 cents and both moments within ±10^10 minutes, the Rust function returns
a result: no overflow, no panic. It says nothing about the amount.

Not covered: inputs outside the ranges.

TL;DR: The cancellation fee calculation never errors out for prices and times within the allowed
ranges.

spec-hash: 96c10137eb0e
-/
def cancellation_fee_no_failure : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    ∃ r, booking_core.fees.cancellation_fee p s c = ok r

/--
For valid inputs where the cancellation is at least 1440 minutes (24 hours) before the start,
exactly 24 hours included, the fee is 0, whatever the price.

Not covered: the fee for later cancellations, inputs outside the ranges.

TL;DR: Cancelling at least 24 hours before the booking starts is always free, whatever the price.

spec-hash: f1ccdf1ab1b6
-/
def cancellation_fee_free_from_24_hours : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    s.val - c.val ≥ 1440 →
    booking_core.fees.cancellation_fee p s c ⦃ r => r.val = 0 ⦄

/--
For valid inputs where the cancellation is less than 120 minutes before the start (119 minutes, at
the start and after it included; exactly 120 excluded), the fee is the full price.

Not covered: earlier cancellations, inputs outside the ranges.

TL;DR: Cancelling less than two hours before the start, or later, always costs the full price.

spec-hash: 2023d3d00320
-/
def cancellation_fee_full_price_under_2_hours : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    s.val - c.val < 120 →
    booking_core.fees.cancellation_fee p s c ⦃ r => r.val = p.val ⦄

/--
For valid inputs where the cancellation is at the start or later (a no-show), the fee is the full
price.

Not covered: cancellations before the start, whether the customer actually showed up (not an input),
             inputs outside the ranges.

TL;DR: Cancelling at or after the start time always costs the customer the full price.

spec-hash: 84cab558c466
-/
def cancellation_fee_full_price_at_or_after_start : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    s.val ≤ c.val →
    booking_core.fees.cancellation_fee p s c ⦃ r => r.val = p.val ⦄

/--
For valid inputs where the cancellation is at least 120 minutes but less than 1440 minutes before
the start, the fee is half the price within half a cent (twice the fee differs from the price by at
most one cent).

Not covered: which way an odd price is rounded (see half_rounds_up), other time windows.

TL;DR: When cancelling between two hours and a day before the start, the fee is about half the
price.

spec-hash: e19168d6eff6
-/
def cancellation_fee_half_band : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    120 ≤ s.val - c.val → s.val - c.val < 1440 →
    booking_core.fees.cancellation_fee p s c ⦃ r =>
      p.val ≤ 2 * r.val + 1 ∧ 2 * r.val ≤ p.val + 1 ⦄

/--
For valid inputs where the cancellation is 120 to 1439 minutes before the start (both included), the
fee is half the price with an odd half cent rounded up (price div 2 plus price mod 2). This is
current behaviour no source states (open question to the owner).

Not covered: other time windows.

TL;DR: For cancellations made 2 to just under 24 hours ahead, the fee is half the price, rounded up.

spec-hash: c1f22f299566
-/
def cancellation_fee_half_rounds_up : Prop :=
  ∀ (p : U64) (s c : I64), validInput p.val s.val c.val →
    120 ≤ s.val - c.val → s.val - c.val ≤ 1439 →
    booking_core.fees.cancellation_fee p s c ⦃ r => r.val = p.val / 2 + p.val % 2 ⦄

/--
For a valid price and start and two valid cancellation moments, the earlier one no later than the
second, both calls succeed, the fee of the earlier cancellation is at most the price, and it is at
most the fee of the later cancellation: cancelling later never costs less.

Not covered: inputs outside the ranges.

TL;DR: For valid inputs, the cancellation fee never exceeds the price and never decreases as
cancellation gets later.

spec-hash: bc805beac219
-/
def cancellation_fee_at_most_price_and_monotone : Prop :=
  ∀ (p : U64) (s c c' : I64), validInput p.val s.val c.val →
    validInput p.val s.val c'.val → c.val ≤ c'.val →
    ∃ r r', booking_core.fees.cancellation_fee p s c = ok r ∧
      booking_core.fees.cancellation_fee p s c' = ok r' ∧
      r.val ≤ p.val ∧ r.val ≤ r'.val

/--
For a valid price and two valid pairs of start and cancellation moments with the same gap between
them, the function gives the same result for both: the fee depends only on the price and the time
between cancellation and start.

Not covered: inputs outside the ranges.

TL;DR: The cancellation fee depends only on the price and the time between booking start and
cancellation.

spec-hash: 2192acac7d68
-/
def cancellation_fee_depends_only_on_lead : Prop :=
  ∀ (p : U64) (s c s' c' : I64), validInput p.val s.val c.val →
    validInput p.val s'.val c'.val → s.val - c.val = s'.val - c'.val →
    booking_core.fees.cancellation_fee p s c = booking_core.fees.cancellation_fee p s' c'

end Spec.Booking.CancellationFee
