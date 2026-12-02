import type { Db } from '../db';
import { findFreeSlots } from '../booking/slots';

/** GET /availability?staff=…&day=…&service=… — used by the public booking page. */
export async function handleAvailability(
  db: Db,
  query: { staff: string; day: string; service: string },
  now: string,
): Promise<{ day: string; slots: string[] }> {
  if (await db.isHoliday(query.day)) {
    return { day: query.day, slots: [] };
  }
  const slots = await findFreeSlots(db, query.staff, query.day, query.service, now);
  return { day: query.day, slots };
}
