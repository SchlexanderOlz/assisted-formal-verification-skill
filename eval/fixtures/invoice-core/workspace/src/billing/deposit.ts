export const DEPOSIT_FROM_CENTS = 200_000;
export const LARGE_PROJECT_FROM_CENTS = 1_000_000;

/**
 * Deposit in cents (net) to invoice when a quote over `quoteNetCents` (net) is accepted.
 */
export function depositForQuote(quoteNetCents: number): number {
  if (quoteNetCents < DEPOSIT_FROM_CENTS) {
    return 0;
  }
  const percent = quoteNetCents >= LARGE_PROJECT_FROM_CENTS ? 50 : 30;
  return Math.round((quoteNetCents * percent) / 10_000) * 100;
}
