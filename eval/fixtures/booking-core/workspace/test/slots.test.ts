import { describe, expect, it } from 'vitest';
import { InMemoryDb, type DbSeed } from '../src/db';
import { findFreeSlots } from '../src/booking/slots';

// 2026-12-07 is a Monday (weekday 1)
const MONDAY = '2026-12-07';
const SUNDAY_BEFORE = '2026-12-06T08:00';

function seed(overrides: Partial<DbSeed> = {}): DbSeed {
  return {
    staff: [{ id: 'anna', name: 'Anna', hours: { 1: { openMin: 9 * 60, closeMin: 12 * 60 } } }],
    services: [{ id: 'cut', name: 'Haircut', durationMin: 30, priceCents: 4000 }],
    bookings: [],
    ...overrides,
  };
}

describe('findFreeSlots', () => {
  it('offers slots on a 15-minute grid from opening time', async () => {
    const slots = await findFreeSlots(new InMemoryDb(seed()), 'anna', MONDAY, 'cut', SUNDAY_BEFORE);
    expect(slots.slice(0, 4)).toEqual(['09:00', '09:15', '09:30', '09:45']);
    expect(slots).not.toContain('12:00');
  });

  it('never offers a slot that overlaps a confirmed booking', async () => {
    const db = new InMemoryDb(
      seed({
        bookings: [
          {
            id: 'b1',
            staffId: 'anna',
            serviceId: 'cut',
            customerId: 'c1',
            start: `${MONDAY}T10:00`,
            end: `${MONDAY}T10:30`,
            status: 'confirmed',
          },
        ],
      }),
    );
    const slots = await findFreeSlots(db, 'anna', MONDAY, 'cut', SUNDAY_BEFORE);
    expect(slots).toContain('09:00');
    expect(slots).not.toContain('09:45');
    expect(slots).not.toContain('10:00');
    expect(slots).not.toContain('10:15');
    expect(slots).toContain('10:45');
  });

  it('ignores cancelled bookings', async () => {
    const db = new InMemoryDb(
      seed({
        bookings: [
          {
            id: 'b1',
            staffId: 'anna',
            serviceId: 'cut',
            customerId: 'c1',
            start: `${MONDAY}T10:00`,
            end: `${MONDAY}T10:30`,
            status: 'cancelled',
          },
        ],
      }),
    );
    const slots = await findFreeSlots(db, 'anna', MONDAY, 'cut', SUNDAY_BEFORE);
    expect(slots).toContain('10:00');
  });

  it('respects the lead time on the same day', async () => {
    const slots = await findFreeSlots(new InMemoryDb(seed()), 'anna', MONDAY, 'cut', `${MONDAY}T09:20`);
    expect(slots[0]).toBe('10:30');
  });

  it('returns no slots on a day off', async () => {
    const tuesday = '2026-12-08';
    const slots = await findFreeSlots(new InMemoryDb(seed()), 'anna', tuesday, 'cut', SUNDAY_BEFORE);
    expect(slots).toEqual([]);
  });

  it('rejects unknown staff', async () => {
    await expect(findFreeSlots(new InMemoryDb(seed()), 'bob', MONDAY, 'cut', SUNDAY_BEFORE)).rejects.toThrow();
  });
});
