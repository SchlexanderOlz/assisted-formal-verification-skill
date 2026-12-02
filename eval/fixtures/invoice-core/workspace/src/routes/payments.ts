import { skontoCents } from '../billing/skonto';
import type { Repo } from '../repo';
import type { PaymentBooking } from '../types';

/** POST /invoices/:id/payments — books an incoming bank transfer for an invoice. */
export async function registerPayment(repo: Repo, invoiceId: string, paidOn: string, amountCents: number): Promise<PaymentBooking> {
  const invoice = await repo.getInvoice(invoiceId);
  if (!invoice) {
    throw new Error(`unknown invoice ${invoiceId}`);
  }
  const others = await repo.invoicesForClient(invoice.clientId);
  const overdueElsewhere = others.some((o) => o.id !== invoice.id && o.paidOn === undefined && o.dueDate < paidOn);
  const discountCents = overdueElsewhere ? 0 : skontoCents(invoice.grossCents, invoice.date, paidOn);
  return {
    invoiceId,
    paidOn,
    amountCents,
    discountCents,
    settled: amountCents + discountCents >= invoice.grossCents,
  };
}
