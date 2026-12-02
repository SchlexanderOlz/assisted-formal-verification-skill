import { toEpochMinutes } from '../time';

/**
 * Fee in cents for cancelling a booked appointment.
 *
 * Cancellations within 48 hours of the appointment cost 50 % of the price;
 * within 2 hours, or after the appointment started, the full price.
 */
export function cancellationFee(priceCents: number, appointmentStart: string, cancelledAt: string): number {
  const minutesBefore = toEpochMinutes(appointmentStart) - toEpochMinutes(cancelledAt);

  if (minutesBefore < 2 * 60) {
    return priceCents;
  }
  if (minutesBefore <= 24 * 60) {
    return Math.round(priceCents / 2);
  }
  return 0;
}
