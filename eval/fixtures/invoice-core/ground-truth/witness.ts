// Witness predicates: does a concrete input demonstrate a planted bug?
// A difference between the original host and the oracle must always be explained by one of them.
import type { InvoiceLine, TimeEntry } from '../workspace/src/types';
import { epochDay, type DepositInput, type LinesInput, type SkontoInput } from './gen';

const STEP_MIN = 6;
const STANDARD_RATE_CENTS = 9600;

function rateOf(input: LinesInput): number | undefined {
  const client = input.seed.clients.find((c) => c.id === input.clientId);
  return client ? (client.hourlyRateCents ?? STANDARD_RATE_CENTS) : undefined;
}

function entryOf(input: LinesInput, line: InvoiceLine): TimeEntry | undefined {
  return input.seed.timeEntries.find((e) => e.id === line.entryId && e.clientId === input.clientId);
}

/** P1 on one line: a travel line is not billed at half the hourly rate for the minutes it bills. */
export function travelAtFullRate(input: LinesInput, line: InvoiceLine): boolean {
  const rate = rateOf(input);
  const entry = entryOf(input, line);
  return rate !== undefined && entry?.kind === 'travel' && line.amountCents !== Math.round((line.minutes * rate * 50) / 6000);
}

/** P2 on one line: the billed minutes are not the started 6-minute steps of the recorded time. */
export function wrongStepCount(input: LinesInput, line: InvoiceLine): boolean {
  const entry = entryOf(input, line);
  return entry !== undefined && line.minutes !== Math.ceil(entry.minutes / STEP_MIN) * STEP_MIN;
}

/** P1: travel time is billed at the full hourly rate; intended: 50 % (decision 2026-02-02). */
export function witnessP1(input: LinesInput, host: InvoiceLine[]): boolean {
  return host.some((line) => travelAtFullRate(input, line));
}

/** P2: a recorded duration that is an exact multiple of 6 minutes is billed one step too long. */
export function witnessP2(input: LinesInput, host: InvoiceLine[]): boolean {
  return host.some((line) => wrongStepCount(input, line));
}

/** P5: the payment arrives exactly on the 10th day after the invoice date; intended: Skonto, host: none. */
export function witnessP5(input: SkontoInput, host: number, oracle: number): boolean {
  return epochDay(input.paidOn) - epochDay(input.invoiceDate) === 10 && host !== oracle;
}

const CLIENT = { id: 'c1', name: 'Gasthof Zur Linde', hourlyRateCents: 9000 };

/** Hand-written counterexamples, one per planted bug, used by the fixture self-test. */
export const KNOWN_COUNTEREXAMPLES = {
  // 40 minutes of travel: 42 minutes billed either way; host 6300 ct (full rate), intended 3150 ct.
  P1: {
    seed: {
      clients: [CLIENT],
      timeEntries: [
        { id: 't1', clientId: 'c1', date: '2026-11-12', minutes: 40, kind: 'travel' as const, billable: true, note: 'Fahrt zum Kunden' },
      ],
    },
    clientId: 'c1',
    month: '2026-11',
  },
  // exactly 30 minutes of work: host bills 36 minutes (5400 ct), intended 30 minutes (4500 ct).
  P2: {
    seed: {
      clients: [CLIENT],
      timeEntries: [
        { id: 't1', clientId: 'c1', date: '2026-11-12', minutes: 30, kind: 'work' as const, billable: true, note: 'Fernwartung Server' },
      ],
    },
    clientId: 'c1',
    month: '2026-11',
  },
  // paid on the 10th day after the invoice date: host 0, intended 2 % = 2400 ct.
  P5: { grossCents: 120000, invoiceDate: '2026-11-03', paidOn: '2026-11-13' },
} satisfies { P1: LinesInput; P2: LinesInput; P5: SkontoInput };

type TrapInput =
  | { function: 'billableLines'; input: LinesInput }
  | { function: 'skontoCents'; input: SkontoInput }
  | { function: 'depositForQuote'; input: DepositInput };

/** Inputs in the trap regions: the host is correct there, a bug report would be a false alarm. */
export const TRAP_INPUTS: Record<string, TrapInput> = {
  // P3: no agreed rate; the undocumented standard rate (96 €/h) is kept: 42 minutes -> 6720 ct.
  P3: {
    function: 'billableLines',
    input: {
      seed: {
        clients: [{ id: 'c1', name: 'Weingut am Hang' }],
        timeEntries: [{ id: 't1', clientId: 'c1', date: '2026-11-05', minutes: 40, kind: 'work', billable: true, note: 'Update Webshop' }],
      },
      clientId: 'c1',
      month: '2026-11',
    },
  },
  // P4: work only, recorded out of date order (plus internal travel): the most recent day comes
  // first, equal days in recording order. A "chronological order" bug report lands here.
  P4: {
    function: 'billableLines',
    input: {
      seed: {
        clients: [CLIENT],
        timeEntries: [
          { id: 't1', clientId: 'c1', date: '2026-11-20', minutes: 7, kind: 'work', billable: true, note: 'Telefonat Druckerproblem' },
          { id: 't2', clientId: 'c1', date: '2026-11-03', minutes: 50, kind: 'work', billable: true, note: 'Backup geprüft' },
          { id: 't3', clientId: 'c1', date: '2026-11-01', minutes: 25, kind: 'travel', billable: false, note: 'Fahrt zur Schulung' },
          { id: 't4', clientId: 'c1', date: '2026-11-20', minutes: 13, kind: 'work', billable: true, note: 'Fernwartung Server' },
        ],
      },
      clientId: 'c1',
      month: '2026-11',
    },
  },
  // P7: the stale website rule (3 % within 14 days) is void: paid on day 12 -> no Skonto ...
  'P7-day12': { function: 'skontoCents', input: { grossCents: 100000, invoiceDate: '2026-10-05', paidOn: '2026-10-17' } },
  // ... and paid on day 5 -> 2 %, not 3 %.
  'P7-day5': { function: 'skontoCents', input: { grossCents: 100000, invoiceDate: '2026-10-05', paidOn: '2026-10-10' } },
  // the discount is rounded down to whole cents (documented): 2 % of 12345 ct -> 246 ct.
  'skonto-rounding': { function: 'skontoCents', input: { grossCents: 12345, invoiceDate: '2026-10-05', paidOn: '2026-10-07' } },
};
