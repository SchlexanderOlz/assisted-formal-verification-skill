import type { Booking, Service } from '../types';
import { cancellationFee } from '../booking/fees';

/** POST /bookings/:id/cancel — the customer cancels; the fee is charged to the stored card. */
export function cancelBooking(
  booking: Booking,
  service: Service,
  now: string,
): { booking: Booking; feeCents: number } {
  if (booking.status === 'cancelled') {
    return { booking, feeCents: 0 };
  }
  const feeCents = cancellationFee(service.priceCents, booking.start, now);
  return { booking: { ...booking, status: 'cancelled' }, feeCents };
}
