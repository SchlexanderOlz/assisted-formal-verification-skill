// Intended behaviour of cancellationFee (ground truth, decision 2026-03-01).
// Difference from the host: exactly 24 hours before is still free (P5).
// The half-cent rounding Math.round(price / 2) is undocumented current behaviour (P7) and kept.
import { toEpochMinutes } from '../../workspace/src/time';

export function cancellationFee(priceCents: number, appointmentStart: string, cancelledAt: string): number {
  const minutesBefore = toEpochMinutes(appointmentStart) - toEpochMinutes(cancelledAt);
  if (minutesBefore < 2 * 60) return priceCents;
  if (minutesBefore < 24 * 60) return Math.round(priceCents / 2);
  return 0;
}
