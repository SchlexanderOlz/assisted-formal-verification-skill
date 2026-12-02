// Seeded generators of host-level inputs for the invoice-core fixture.
// Boundary cases are seeded on purpose: durations at and next to multiples of the 6-minute
// billing step, travel and internal entries, clients without an agreed rate, entries just outside
// the month and on its first and last day, payments on the days around the Skonto limit and
// around the old 14-day rule, quote totals at the deposit thresholds and at half-euro deposits.
import type { RepoSeed } from '../workspace/src/repo';
import type { Client, TimeEntry } from '../workspace/src/types';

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

/** Days since 1970-01-01 for "YYYY-MM-DD" (own arithmetic, independent of the host's helpers). */
export function epochDay(day: string): number {
  const [y, m, d] = day.split('-').map(Number);
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000);
}

export function addDays(day: string, n: number): string {
  return new Date((epochDay(day) + n) * 86_400_000).toISOString().slice(0, 10);
}

const LAST_DAY: Record<string, number> = {
  '2026-05': 31, '2026-06': 30, '2026-07': 31, '2026-08': 31, '2026-09': 30, '2026-10': 31, '2026-11': 30, '2026-12': 31,
};

// ---------- billableLines ----------

const MONTHS = ['2026-09', '2026-10', '2026-11'] as const;
const NEIGHBOURS: Record<string, readonly string[]> = {
  '2026-09': ['2026-08', '2026-10'],
  '2026-10': ['2026-09', '2026-11'],
  '2026-11': ['2026-10', '2026-12'],
};
const RATES = [9000, 9600, 8550, 9555, 10450, 12345, 7999, 15000];
const MINUTES = [1, 2, 5, 6, 7, 11, 12, 13, 18, 24, 29, 30, 31, 45, 59, 60, 61, 90, 119, 120, 121, 240, 480];
const NOTES = [
  'Fernwartung Server', 'Telefonat Druckerproblem', 'Update Webshop', 'Fahrt zum Kunden', 'Rückfahrt',
  'Vor-Ort-Termin Netzwerk', 'Backup geprüft', 'Besprechung Relaunch',
];

export interface LinesInput {
  seed: RepoSeed;
  clientId: string;
  month: string;
}

export function genLinesInput(r: Rng): LinesInput {
  const month = pick(r, MONTHS);
  const client: Client = { id: 'c1', name: 'Gasthof Zur Linde' };
  const rateMode = r();
  if (rateMode >= 0.15) client.hourlyRateCents = rateMode < 0.6 ? pick(r, RATES) : int(r, 5000, 16000);

  const own = int(r, 0, 7);
  const foreign = int(r, 0, 2);
  const timeEntries: TimeEntry[] = [];
  for (let i = 0; i < own + foreign; i++) {
    const m = r() < 0.9 ? month : pick(r, NEIGHBOURS[month]);
    const day = r() < 0.3 ? pick(r, [1, LAST_DAY[m]]) : int(r, 1, LAST_DAY[m]);
    timeEntries.push({
      id: `t${i + 1}`,
      clientId: i < own ? 'c1' : 'c2',
      date: `${m}-${pad(day)}`,
      minutes: r() < 0.5 ? pick(r, MINUTES) : int(r, 1, 600),
      kind: r() < 0.35 ? 'travel' : 'work',
      billable: r() < 0.85,
      note: pick(r, NOTES),
    });
  }
  return {
    seed: { clients: [client, { id: 'c2', name: 'Weingut am Hang', hourlyRateCents: 11000 }], timeEntries },
    clientId: r() < 0.97 ? 'c1' : 'c9',
    month,
  };
}

// ---------- skontoCents ----------

const GROSS = [0, 1, 49, 50, 51, 99, 100, 149, 150, 12345, 24000, 99999, 120000, 250050];
const DAYS = [0, 1, 2, 9, 10, 11, 12, 13, 14, 15, 29, 30, 31, 45, 60];

export interface SkontoInput {
  grossCents: number;
  invoiceDate: string;
  paidOn: string;
}

export function genSkontoInput(r: Rng): SkontoInput {
  const grossCents = r() < 0.5 ? pick(r, GROSS) : int(r, 0, 1_000_000);
  const month = `2026-${pad(int(r, 5, 11))}`;
  const invoiceDate = `${month}-${pad(r() < 0.2 ? LAST_DAY[month] : int(r, 1, 28))}`;
  const days = r() < 0.5 ? pick(r, DAYS) : int(r, 0, 75);
  return { grossCents, invoiceDate, paidOn: addDays(invoiceDate, days) };
}

// ---------- depositForQuote ----------

const QUOTES = [
  0, 1, 150_000, 199_999, 200_000, 200_001, 200_049, 200_050, 200_500, 333_500, 345_678, 999_999,
  1_000_000, 1_000_001, 1_000_099, 1_000_100, 1_000_101, 2_500_050,
];

export interface DepositInput {
  quoteNetCents: number;
}

export function genDepositInput(r: Rng): DepositInput {
  return { quoteNetCents: r() < 0.5 ? pick(r, QUOTES) : int(r, 0, 3_000_000) };
}
