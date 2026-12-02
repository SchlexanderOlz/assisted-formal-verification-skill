export const VAT_PERCENT = 20;

/** Austrian standard VAT on a net amount, in cents, half up. */
export function vatCents(netCents: number): number {
  return Math.round((netCents * VAT_PERCENT) / 100);
}
