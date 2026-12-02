// Intended behaviour of billableLines (ground truth).
// Differences from the host:
// - P1: travel time is billed at 50 % of the hourly rate (decision 2026-02-02, docs, AGB § 5 (2));
//   the host ignores the entry kind for the amount and bills travel at the full rate.
// - P2: every *started* 6-minute step is billed (decision 2025-03-10), i.e. ceil(minutes / 6) * 6;
//   the host computes (floor(minutes / 6) + 1) * 6 and bills exact multiples one step too long.
// Everything else is current behaviour that the intended behaviour keeps:
// - P3: clients without an agreed rate are billed at an undocumented standard rate of 96 €/h;
// - P4: the undocumented line order: most recent day first, equal days in recording order
//   (stable sort). A "chronological" claim is refuted by work-only inputs, where no bug applies;
// - per-line amounts rounded half up to whole cents (documented in docs and rules).
import type { Repo } from '../../workspace/src/repo';
import type { InvoiceLine } from '../../workspace/src/types';

export const BILLING_STEP_MIN = 6;
export const STANDARD_RATE_CENTS = 9600;
export const TRAVEL_RATE_PERCENT = 50;

export async function billableLines(repo: Repo, clientId: string, month: string): Promise<InvoiceLine[]> {
  const client = await repo.getClient(clientId);
  if (!client) {
    throw new Error(`unknown client ${clientId}`);
  }
  const rateCents = client.hourlyRateCents ?? STANDARD_RATE_CENTS;
  const lines: InvoiceLine[] = [];
  for (const entry of await repo.timeEntries(clientId, month)) {
    if (!entry.billable) continue;
    const minutes = Math.ceil(entry.minutes / BILLING_STEP_MIN) * BILLING_STEP_MIN;
    const percent = entry.kind === 'travel' ? TRAVEL_RATE_PERCENT : 100;
    lines.push({
      entryId: entry.id,
      date: entry.date,
      kind: entry.kind,
      text: entry.note,
      minutes,
      amountCents: Math.round((minutes * rateCents * percent) / 6000),
    });
  }
  return lines.sort((a, b) => b.date.localeCompare(a.date));
}
