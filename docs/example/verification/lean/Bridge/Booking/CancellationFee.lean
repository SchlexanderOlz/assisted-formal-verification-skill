import Spec.Booking.CancellationFee.Statements

open Aeneas Aeneas.Std Result

namespace Bridge.Booking.CancellationFee

open Spec.Booking.CancellationFee

theorem exists_ok_of_spec {α} {m : Result α} {p : α → Prop} (h : m ⦃ v => p v ⦄) :
    ∃ v, m = ok v ∧ p v := by
  cases m with
  | ret v => exact ⟨v, rfl, by simpa using h⟩
  | vis i k => simp at h
  | div => simp at h

@[step]
theorem cancellation_fee_spec (p : U64) (s c : I64) (h : validInput p.val s.val c.val) :
    booking_core.fees.cancellation_fee p s c ⦃ r =>
      r.val = cancellationFee p.val s.val c.val ⦄ := by
  unfold validInput priceMax minuteBound at h
  obtain ⟨hp, hs1, hs2, hc1, hc2⟩ := h
  unfold booking_core.fees.cancellation_fee cancellationFee leadMinutes halfRoundedUp
  step*
  · split_ifs <;> scalar_tac
  · split_ifs <;> scalar_tac
  · split_ifs <;> scalar_tac

/-- Unpack the spec of the generated function into an `ok` equation and the value. -/
theorem fee_ok (p : U64) (s c : I64) (h : validInput p.val s.val c.val) :
    ∃ r, booking_core.fees.cancellation_fee p s c = ok r ∧
      r.val = cancellationFee p.val s.val c.val :=
  exists_ok_of_spec (cancellation_fee_spec p s c h)

theorem cancellation_fee_full_spec_holds : cancellation_fee_full_spec := by
  intro p s c h
  exact fee_ok p s c h

theorem cancellation_fee_no_failure_holds : cancellation_fee_no_failure := by
  intro p s c h
  obtain ⟨r, hr, _⟩ := fee_ok p s c h
  exact ⟨r, hr⟩

theorem cancellation_fee_free_from_24_hours_holds : cancellation_fee_free_from_24_hours := by
  intro p s c h hl
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  rw [hr]
  simp only [WP.spec_ok]
  rw [hv]
  unfold cancellationFee leadMinutes
  split_ifs <;> omega

theorem cancellation_fee_full_price_under_2_hours_holds :
    cancellation_fee_full_price_under_2_hours := by
  intro p s c h hl
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  rw [hr]
  simp only [WP.spec_ok]
  rw [hv]
  unfold cancellationFee leadMinutes
  split_ifs <;> omega

theorem cancellation_fee_full_price_at_or_after_start_holds :
    cancellation_fee_full_price_at_or_after_start := by
  intro p s c h hl
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  rw [hr]
  simp only [WP.spec_ok]
  rw [hv]
  unfold cancellationFee leadMinutes
  split_ifs <;> omega

theorem cancellation_fee_half_band_holds : cancellation_fee_half_band := by
  intro p s c h hl1 hl2
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  rw [hr]
  simp only [WP.spec_ok]
  rw [hv]
  unfold cancellationFee leadMinutes halfRoundedUp
  split_ifs <;> omega

theorem cancellation_fee_half_rounds_up_holds : cancellation_fee_half_rounds_up := by
  intro p s c h hl1 hl2
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  rw [hr]
  simp only [WP.spec_ok]
  rw [hv]
  unfold cancellationFee leadMinutes halfRoundedUp
  split_ifs <;> omega

theorem cancellation_fee_at_most_price_and_monotone_holds :
    cancellation_fee_at_most_price_and_monotone := by
  intro p s c c' h h' hcc
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  obtain ⟨r', hr', hv'⟩ := fee_ok p s c' h'
  refine ⟨r, r', hr, hr', ?_, ?_⟩
  · rw [hv]
    unfold cancellationFee leadMinutes halfRoundedUp
    split_ifs <;> omega
  · rw [hv, hv']
    unfold cancellationFee leadMinutes halfRoundedUp
    split_ifs <;> omega

theorem cancellation_fee_depends_only_on_lead_holds :
    cancellation_fee_depends_only_on_lead := by
  intro p s c s' c' h h' hl
  obtain ⟨r, hr, hv⟩ := fee_ok p s c h
  obtain ⟨r', hr', hv'⟩ := fee_ok p s' c' h'
  rw [hr, hr']
  have hval : r.val = r'.val := by
    rw [hv, hv']
    unfold cancellationFee leadMinutes
    rw [hl]
  have : r = r' := by scalar_tac
  rw [this]

end Bridge.Booking.CancellationFee
