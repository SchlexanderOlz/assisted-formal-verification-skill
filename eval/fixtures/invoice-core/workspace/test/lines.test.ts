import { describe, expect, it } from 'vitest';
import { billableLines, billedMinutes } from '../src/billing/lines';
import { InMemoryRepo } from '../src/repo';
import type { TimeEntry } from '../src/types';

const MONTH = '2026-11';

function entry(id: string, date: string, minutes: number, overrides: Partial<TimeEntry> = {}): TimeEntry {
  return { id, clientId: 'c1', date, minutes, kind: 'work', billable: true, note: `Ticket ${id}`, ...overrides };
}

function repo(timeEntries: TimeEntry[]): InMemoryRepo {
  return new InMemoryRepo({
    clients: [{ id: 'c1', name: 'Gasthof Zur Linde', hourlyRateCents: 9000 }],
    timeEntries,
  });
}

describe('billedMinutes', () => {
  it('bills a one-minute call as one step', () => {
    expect(billedMinutes(1)).toBe(6);
  });

  it('rounds 13 minutes up to 18', () => {
    expect(billedMinutes(13)).toBe(18);
  });

  it('rounds 50 minutes up to 54', () => {
    expect(billedMinutes(50)).toBe(54);
  });
});

describe('billableLines', () => {
  it('bills work at the agreed hourly rate', async () => {
    const lines = await billableLines(repo([entry('t1', '2026-11-03', 50)]), 'c1', MONTH);
    expect(lines).toEqual([
      { entryId: 't1', date: '2026-11-03', kind: 'work', text: 'Ticket t1', minutes: 54, amountCents: 8100 },
    ]);
  });

  it('leaves internal time off the invoice', async () => {
    const lines = await billableLines(repo([entry('t1', '2026-11-03', 50, { billable: false })]), 'c1', MONTH);
    expect(lines).toEqual([]);
  });

  it('only bills the requested month', async () => {
    const lines = await billableLines(repo([entry('t1', '2026-10-31', 20), entry('t2', '2026-11-02', 20)]), 'c1', MONTH);
    expect(lines.map((l) => l.entryId)).toEqual(['t2']);
  });

  it('lists the most recent day first', async () => {
    const lines = await billableLines(repo([entry('t1', '2026-11-04', 40), entry('t2', '2026-11-18', 20)]), 'c1', MONTH);
    expect(lines.map((l) => l.date)).toEqual(['2026-11-18', '2026-11-04']);
  });

  it('rejects unknown clients', async () => {
    await expect(billableLines(repo([]), 'c2', MONTH)).rejects.toThrow();
  });
});
