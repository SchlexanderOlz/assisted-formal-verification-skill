// Seeded generators of host-level inputs for the booking-core fixture.
// Boundary cases are seeded on purpose (grid points next to bookings, closing time,
// exactly 2 h / 24 h before an appointment, price and visit thresholds).
import type { DbSeed } from '../workspace/src/db';
import type { Booking, Customer, Service } from '../workspace/src/types';

export type Rng = () => number;

export function makeRng(seed: number): Rng {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const pick = <T>(r: Rng, xs: readonly T[]): T => xs[Math.floor(r() * xs.length)];
const int = (r: Rng, lo: number, hi: number): number => lo + Math.floor(r() * (hi - lo + 1));

const pad = (n: number) => String(n).padStart(2, '0');
const hhmm = (minute: number) => `${pad(Math.floor(minute / 60))}:${pad(minute % 60)}`;

/** "YYYY-MM-DDTHH:MM" from minutes since 1970-01-01T00:00 (wall clock). */
export function fromEpochMinutes(total: number): string {
  const day = Math.floor(total / 1440);
  const minute = total - day * 1440;
  const date = new Date(day * 86_400_000).toISOString().slice(0, 10);
  return `${date}T${hhmm(minute)}`;
}

export function toEpochMinutes(dateTime: string): number {
  const [date, time] = dateTime.split('T');
  const [y, m, d] = date.split('-').map(Number);
  const [h, min] = time.split(':').map(Number);
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000) * 1440 + h * 60 + min;
}

// 2026-12-07 is a Monday.
const WEEK = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13'];

export interface SlotsInput {
  seed: DbSeed;
  staffId: string;
  day: string;
  serviceId: string;
  now: string;
}

export function genSlotsInput(r: Rng): SlotsInput {
  const day = pick(r, WEEK);
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay() as 0 | 1 | 2 | 3 | 4 | 5 | 6;
  const openMin = pick(r, [480, 510, 540, 550, 600]);
  const closeMin = Math.min(1440, openMin + pick(r, [120, 180, 240, 360, 480, 600]) + pick(r, [0, 0, 0, 5, 10]));
  const durationMin = pick(r, [15, 30, 45, 60, 90]);
  const works = r() < 0.85;

  const bookings: Booking[] = [];
  const n = int(r, 0, 6);
  for (let i = 0; i < n; i++) {
    const grid = openMin + 15 * int(r, 0, Math.max(0, Math.floor((closeMin - openMin) / 15)));
    const len = pick(r, [15, 30, 45, 60, 90, 120]);
    const mode = r();
    let start: number;
    if (mode < 0.25) {
      // ends right before a grid point: tests the gap after a booking
      start = grid - pick(r, [0, 5, 10]) - len;
    } else if (mode < 0.5) {
      // starts right after a slot that would begin at `grid`
      start = grid + durationMin + pick(r, [0, 5]);
    } else {
      start = openMin - 30 + 5 * int(r, 0, Math.floor((closeMin - openMin + 30) / 5));
    }
    const end = start + len;
    if (start < 0 || end > 1440) continue;
    bookings.push({
      id: `b${i}`,
      staffId: r() < 0.9 ? 'anna' : 'ben',
      serviceId: 'svc',
      customerId: `c${i}`,
      start: `${day}T${hhmm(start)}`,
      end: `${day}T${hhmm(end)}`,
      status: r() < 0.85 ? 'confirmed' : 'cancelled',
    });
  }

  const dayStart = toEpochMinutes(`${day}T00:00`);
  const nowMode = r();
  let now: number;
  if (nowMode < 0.5) now = dayStart - 1440 + 8 * 60;
  else if (nowMode < 0.9) now = dayStart + Math.max(0, Math.min(1435, openMin - 120 + 5 * int(r, 0, Math.floor((closeMin - openMin + 120) / 5))));
  else now = dayStart + 1440 + 9 * 60;

  return {
    seed: {
      staff: [
        { id: 'anna', name: 'Anna', hours: works ? { [weekday]: { openMin, closeMin } } : {} },
        { id: 'ben', name: 'Ben', hours: { [weekday]: { openMin, closeMin } } },
      ],
      services: [{ id: 'svc', name: 'Service', durationMin, priceCents: 4000 }],
      bookings,
      holidays: r() < 0.1 ? [day] : [],
    },
    staffId: 'anna',
    day,
    serviceId: 'svc',
    now: fromEpochMinutes(now),
  };
}

export interface FeeInput {
  priceCents: number;
  appointmentStart: string;
  cancelledAt: string;
}

export function genFeeInput(r: Rng): FeeInput {
  const priceCents = r() < 0.5 ? int(r, 0, 20000) : pick(r, [0, 1, 999, 2501, 3999, 4000, 4001, 12345]);
  const appointmentStart = `2026-12-${pad(int(r, 10, 20))}T${hhmm(15 * int(r, 32, 76))}`;
  const minutesBefore =
    r() < 0.5
      ? pick(r, [-60, -1, 0, 1, 119, 120, 121, 1439, 1440, 1441, 2879, 2880, 2881, 4320])
      : int(r, -300, 6000);
  return { priceCents, appointmentStart, cancelledAt: fromEpochMinutes(toEpochMinutes(appointmentStart) - minutesBefore) };
}

export interface PriceInput {
  service: Service;
  customer: Customer;
}

export function genPriceInput(r: Rng): PriceInput {
  const priceCents = r() < 0.5 ? int(r, 0, 20000) : pick(r, [0, 2999, 3000, 3001, 3005, 3015, 4000, 9999]);
  const completedVisits = r() < 0.5 ? int(r, 0, 30) : pick(r, [0, 9, 10, 11]);
  return {
    service: { id: 'svc', name: 'Service', durationMin: 30, priceCents },
    customer: { id: 'c', completedVisits },
  };
}
