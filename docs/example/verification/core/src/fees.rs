//! Cancellation fee (policy of 2026-03-01, see vault/decisions/2026-03-01-cancellation-policy.md).
//!
//! Verified against `Spec.Booking.CancellationFee` in verification/lean.

/// Fee in cents for cancelling an appointment.
///
/// - `price_cents`: price of the booked service, `0..=1_000_000_000_000`.
/// - `appointment_start_min`, `cancelled_at_min`: salon wall-clock minutes since
///   1970-01-01T00:00, each in `-10_000_000_000..=10_000_000_000`.
///
/// Free from 24 hours before the start on; 50 % (an odd half cent rounded up) from 2 hours
/// up to less than 24 hours before; the full price less than 2 hours before, at or after the
/// start.
pub fn cancellation_fee(price_cents: u64, appointment_start_min: i64, cancelled_at_min: i64) -> u64 {
    let lead = appointment_start_min - cancelled_at_min;
    if lead >= 1440 {
        0
    } else if lead >= 120 {
        price_cents / 2 + price_cents % 2
    } else {
        price_cents
    }
}
