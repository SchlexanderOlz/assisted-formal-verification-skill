/-
Cancellation fee: executable reference definitions (Lean-native types, no generated code).

Inputs as in signature.md: the price in cents, the appointment start and the moment of the
cancellation in minutes since 1970-01-01T00:00 (salon wall clock).
-/

namespace Spec.Booking.CancellationFee

/-- Highest valid price in cents. -/
def priceMax : Nat := 1000000000000

/-- Valid moments lie in `[-minuteBound, minuteBound]` (epoch minutes). -/
def minuteBound : Int := 10000000000

/-- Exactly the valid input ranges of signature.md. -/
def validInput (price : Nat) (start cancelledAt : Int) : Prop :=
  price ≤ priceMax ∧
    -minuteBound ≤ start ∧ start ≤ minuteBound ∧
    -minuteBound ≤ cancelledAt ∧ cancelledAt ≤ minuteBound

/-- Minutes between the cancellation and the appointment start (negative: after the start). -/
def leadMinutes (start cancelledAt : Int) : Int := start - cancelledAt

/-- Half of the price; an odd half cent is rounded up. -/
def halfRoundedUp (price : Nat) : Nat := (price + 1) / 2

/-- The cancellation fee (decision 2026-03-01): free from 24 hours before the start on,
50 % (half cent rounded up) from 2 hours up to less than 24 hours before, otherwise the
full price (less than 2 hours before, at or after the start). -/
def cancellationFee (price : Nat) (start cancelledAt : Int) : Nat :=
  if leadMinutes start cancelledAt ≥ 24 * 60 then 0
  else if leadMinutes start cancelledAt ≥ 2 * 60 then halfRoundedUp price
  else price

#eval cancellationFee 4000 2880 0     -- 0     (two days before)
#eval cancellationFee 4000 1440 0     -- 0     (exactly 24 hours before)
#eval cancellationFee 4001 1439 0     -- 2001  (just under 24 hours)
#eval cancellationFee 4000 120 0      -- 2000  (exactly 2 hours before)
#eval cancellationFee 4000 119 0      -- 4000  (just under 2 hours)
#eval cancellationFee 4000 0 30       -- 4000  (after the start)

end Spec.Booking.CancellationFee
