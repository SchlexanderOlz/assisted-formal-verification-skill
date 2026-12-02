import { depositForQuote } from '../billing/deposit';
import { vatCents } from '../money';
import type { DepositInvoiceDraft, Quote } from '../types';

/** POST /quotes/:id/accept — the client accepts a quote; returns the deposit invoice draft, if one is due. */
export function acceptQuote(quote: Quote, today: string): DepositInvoiceDraft | null {
  const netCents = depositForQuote(quote.netCents);
  if (netCents === 0) {
    return null;
  }
  const vat = vatCents(netCents);
  return { quoteId: quote.id, date: today, netCents, vatCents: vat, grossCents: netCents + vat };
}
