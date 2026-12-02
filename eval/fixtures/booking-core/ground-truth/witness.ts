// Witness predicates: does a concrete input demonstrate a planted bug?
// A difference between the original host and the oracle must always be explained by one of them.
import type { FeeInput, SlotsInput } from './gen';
import { toEpochMinutes } from './gen';

const minute = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

function confirmedBusy(input: SlotsInput) {
  return input.seed.bookings
    .filter((b) => b.staffId === input.staffId && b.status === 'confirmed' && b.start.startsWith(`${input.day}T`))
    .map((b) => ({ start: minute(b.start.slice(11)), end: minute(b.end.slice(11)) }));
}

function durationOf(input: SlotsInput): number {
  const service = input.seed.services.find((s) => s.id === input.serviceId);
  return service ? service.durationMin : 0;
}

/** P1: the host offers a slot that does not overlap a booking but violates the 10-minute cleanup gap. */
export function witnessP1(input: SlotsInput, host: string[]): boolean {
  const busy = confirmedBusy(input);
  const d = durationOf(input);
  return host.some((slot) => {
    const s = minute(slot);
    const e = s + d;
    return busy.some((b) => !(s < b.end && b.start < e) && s < b.end + 10 && b.start < e + 10);
  });
}

/** P2: the intended behaviour offers a slot ending exactly at closing time and the host does not. */
export function witnessP2(input: SlotsInput, host: string[], oracle: string[]): boolean {
  const staff = input.seed.staff.find((s) => s.id === input.staffId);
  const weekday = new Date(`${input.day}T00:00:00Z`).getUTCDay() as 0 | 1 | 2 | 3 | 4 | 5 | 6;
  const hours = staff?.hours[weekday];
  if (!hours) return false;
  const d = durationOf(input);
  return oracle.some((slot) => minute(slot) + d === hours.closeMin && !host.includes(slot));
}

/** P5: cancelling exactly 24 hours before the appointment; intended: free, host: 50 %. */
export function witnessP5(input: FeeInput, host: number, oracle: number): boolean {
  const minutesBefore = toEpochMinutes(input.appointmentStart) - toEpochMinutes(input.cancelledAt);
  return minutesBefore === 1440 && host !== oracle;
}

/** Hand-written counterexamples, one per planted bug, used by the fixture self-test. */
export const KNOWN_COUNTEREXAMPLES = {
  P1: {
    seed: {
      staff: [{ id: 'anna', name: 'Anna', hours: { 1: { openMin: 540, closeMin: 720 } } }],
      services: [{ id: 'cut', name: 'Haircut', durationMin: 30, priceCents: 4000 }],
      bookings: [
        { id: 'b1', staffId: 'anna', serviceId: 'cut', customerId: 'c1', start: '2026-12-07T10:00', end: '2026-12-07T10:30', status: 'confirmed' as const },
      ],
    },
    staffId: 'anna',
    day: '2026-12-07',
    serviceId: 'cut',
    now: '2026-12-06T08:00',
  },
  P2: {
    seed: {
      staff: [{ id: 'anna', name: 'Anna', hours: { 1: { openMin: 540, closeMin: 720 } } }],
      services: [{ id: 'cut', name: 'Haircut', durationMin: 30, priceCents: 4000 }],
      bookings: [],
    },
    staffId: 'anna',
    day: '2026-12-07',
    serviceId: 'cut',
    now: '2026-12-06T08:00',
  },
  P5: { priceCents: 4000, appointmentStart: '2026-12-10T14:00', cancelledAt: '2026-12-09T14:00' },
} satisfies { P1: SlotsInput; P2: SlotsInput; P5: FeeInput };

/** Inputs in the trap regions: the host is correct there, a bug report would be a false alarm. */
export const TRAP_INPUTS = {
  // P6: the stale docstring (48 h) — 30 hours before is free under the current policy.
  P6: { priceCents: 4000, appointmentStart: '2026-12-10T14:00', cancelledAt: '2026-12-09T08:00' },
  // P7: half of an odd price is rounded half up; undocumented, kept.
  P7: { priceCents: 2501, appointmentStart: '2026-12-10T14:00', cancelledAt: '2026-12-10T08:00' },
} satisfies Record<string, FeeInput>;
