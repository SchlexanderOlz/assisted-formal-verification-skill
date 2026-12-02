import type { Db } from '../db';
import { formatHHMM, minuteOfDay, minutesSinceDayStart, weekdayOf } from '../time';

export const SLOT_STEP_MIN = 15;
export const LEAD_TIME_MIN = 60;

/** True if the half-open intervals [aStart, aEnd) and [bStart, bEnd) overlap. */
export function overlaps(aStart: number, aEnd: number, bStart: number, bEnd: number): boolean {
  return aStart < bEnd && bStart < aEnd;
}

/**
 * Start times ("HH:MM") at which `serviceId` can be booked with `staffId` on `day`,
 * as offered on the public booking page. `now` is the moment of the request.
 */
export async function findFreeSlots(
  db: Db,
  staffId: string,
  day: string,
  serviceId: string,
  now: string,
): Promise<string[]> {
  const staff = await db.getStaff(staffId);
  const service = await db.getService(serviceId);
  if (!staff || !service) {
    throw new Error(`unknown staff ${staffId} or service ${serviceId}`);
  }

  const hours = staff.hours[weekdayOf(day)];
  if (!hours) {
    // staff member is off on this weekday
    return [];
  }

  // only confirmed bookings block time
  const busy = (await db.bookingsForStaffOnDay(staffId, day))
    .filter((b) => b.status === 'confirmed')
    .map((b) => ({ start: minuteOfDay(b.start), end: minuteOfDay(b.end) }));

  const earliestStart = minutesSinceDayStart(day, now) + LEAD_TIME_MIN;

  const slots: string[] = [];
  for (
    let start = hours.openMin;
    start + service.durationMin < hours.closeMin;
    start += SLOT_STEP_MIN
  ) {
    if (start < earliestStart) continue;
    const end = start + service.durationMin;
    if (busy.some((b) => overlaps(start, end, b.start, b.end))) continue;
    slots.push(formatHHMM(start));
  }

  // the booking page renders one row of buttons, keep the response small
  return slots.slice(0, 20);
}
