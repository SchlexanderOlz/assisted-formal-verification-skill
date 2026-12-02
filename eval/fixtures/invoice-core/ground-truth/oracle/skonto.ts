// Intended behaviour of skontoCents (ground truth, decision 2026-04-01, docs, AGB § 6 (2)).
// Difference from the host:
// - P5: a payment that arrives exactly on the 10th day after the invoice date still gets the
//   Skonto ("spätestens am 10. Tag", "bis einschließlich"); the host uses days < 10.
// Not differences (the host is right there):
// - P7: the website snapshot site/zahlungsbedingungen.html (modified 2024-05-13) still shows the
//   old rule of decision 2024-05-06 (3 % within 14 days), which decision 2026-04-01 voided;
// - P6: no Skonto while another invoice of the client is overdue (decision 2026-06-15, AGB § 6 (3))
//   needs data this unit doesn't get; the caller registerPayment enforces it;
// - the discount is rounded down to whole cents (documented).
// The host's own day arithmetic is used so that invalid dates fail with the same error.
import { daysBetween } from '../../workspace/src/dates';

export function skontoCents(grossCents: number, invoiceDate: string, paidOn: string): number {
  const days = daysBetween(invoiceDate, paidOn);
  if (days <= 10) {
    return Math.floor((grossCents * 2) / 100);
  }
  return 0;
}
