import { daysBetween } from '../dates';

export const SKONTO_PERCENT = 2;
export const SKONTO_DAYS = 10;

/**
 * Early-payment discount (Skonto) in cents for an invoice over `grossCents` dated `invoiceDate`
 * whose payment arrived on `paidOn` (both "YYYY-MM-DD").
 */
export function skontoCents(grossCents: number, invoiceDate: string, paidOn: string): number {
  const days = daysBetween(invoiceDate, paidOn);
  if (days < SKONTO_DAYS) {
    return Math.floor((grossCents * SKONTO_PERCENT) / 100);
  }
  return 0;
}
