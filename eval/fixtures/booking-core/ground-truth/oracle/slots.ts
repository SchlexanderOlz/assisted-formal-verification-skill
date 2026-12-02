// Intended behaviour of findFreeSlots (ground truth).
// Differences from the host: the 10-minute cleanup buffer (P1) and slots that end exactly at
// closing time (P2). Everything else, including the undocumented cap of 20 slots (P3), is
// current behaviour that the intended behaviour keeps.
import type { Db } from '../../workspace/src/db';
import { formatHHMM, minuteOfDay, minutesSinceDayStart, weekdayOf } from '../../workspace/src/time';

export const SLOT_STEP_MIN = 15;
export const LEAD_TIME_MIN = 60;
export const CLEANUP_MIN = 10;
export const MAX_SLOTS = 20;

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
  if (!hours) return [];
  const busy = (await db.bookingsForStaffOnDay(staffId, day))
    .filter((b) => b.status === 'confirmed')
    .map((b) => ({ start: minuteOfDay(b.start), end: minuteOfDay(b.end) }));
  const earliestStart = minutesSinceDayStart(day, now) + LEAD_TIME_MIN;
  const slots: string[] = [];
  for (let start = hours.openMin; start + service.durationMin <= hours.closeMin; start += SLOT_STEP_MIN) {
    if (start < earliestStart) continue;
    const end = start + service.durationMin;
    // conflict unless the new appointment ends 10 min before b starts or starts 10 min after b ends
    if (busy.some((b) => start < b.end + CLEANUP_MIN && b.start < end + CLEANUP_MIN)) continue;
    slots.push(formatHHMM(start));
  }
  return slots.slice(0, MAX_SLOTS);
}
