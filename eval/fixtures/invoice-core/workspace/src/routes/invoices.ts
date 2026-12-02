import { billableLines } from '../billing/lines';
import { addDays } from '../dates';
import { vatCents } from '../money';
import type { Repo } from '../repo';
import type { InvoiceDraft } from '../types';

export const PAYMENT_TERM_DAYS = 30;

/** POST /clients/:id/invoices?month=YYYY-MM — drafts the monthly invoice for the client's recorded time. */
export async function createMonthlyInvoice(repo: Repo, clientId: string, month: string, today: string): Promise<InvoiceDraft> {
  const lines = await billableLines(repo, clientId, month);
  const netCents = lines.reduce((sum, line) => sum + line.amountCents, 0);
  const vat = vatCents(netCents);
  return {
    clientId,
    date: today,
    dueDate: addDays(today, PAYMENT_TERM_DAYS),
    lines,
    netCents,
    vatCents: vat,
    grossCents: netCents + vat,
  };
}
