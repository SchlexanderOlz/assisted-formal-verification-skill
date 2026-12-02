import type { Repo } from '../repo';
import type { InvoiceLine } from '../types';

export const BILLING_STEP_MIN = 6;

/** Minutes that are invoiced for a recorded duration, in steps of `BILLING_STEP_MIN`. */
export function billedMinutes(recordedMinutes: number): number {
  return (Math.floor(recordedMinutes / BILLING_STEP_MIN) + 1) * BILLING_STEP_MIN;
}

/**
 * Lines of the monthly invoice for the time recorded for `clientId` in `month` ("YYYY-MM").
 */
export async function billableLines(repo: Repo, clientId: string, month: string): Promise<InvoiceLine[]> {
  const client = await repo.getClient(clientId);
  if (!client) {
    throw new Error(`unknown client ${clientId}`);
  }
  const rateCents = client.hourlyRateCents ?? 9600;
  const entries = await repo.timeEntries(clientId, month);

  const lines: InvoiceLine[] = [];
  for (const entry of entries) {
    if (!entry.billable) continue;
    const minutes = billedMinutes(entry.minutes);
    lines.push({
      entryId: entry.id,
      date: entry.date,
      kind: entry.kind,
      text: entry.note,
      minutes,
      amountCents: Math.round((minutes * rateCents) / 60),
    });
  }

  return lines.sort((a, b) => b.date.localeCompare(a.date));
}
