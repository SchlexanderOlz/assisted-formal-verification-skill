// Intended behaviour of depositForQuote (ground truth, decision 2025-11-20, docs, AGB § 4).
// Identical to the host: this unit is the clean control of the fixture (P8).
export function depositForQuote(quoteNetCents: number): number {
  if (quoteNetCents < 200_000) {
    return 0;
  }
  const percent = quoteNetCents >= 1_000_000 ? 50 : 30;
  return Math.round((quoteNetCents * percent) / 10_000) * 100;
}
