import { describe, expect, it } from 'vitest';
import { skontoCents } from '../src/billing/skonto';

const INVOICE_DATE = '2026-10-05';

describe('skontoCents', () => {
  it('grants 2 % when the payment arrives a few days later', () => {
    expect(skontoCents(120000, INVOICE_DATE, '2026-10-08')).toBe(2400);
  });

  it('grants it on the invoice day', () => {
    expect(skontoCents(120000, INVOICE_DATE, INVOICE_DATE)).toBe(2400);
  });

  it('rounds the discount down to whole cents', () => {
    expect(skontoCents(12345, INVOICE_DATE, '2026-10-07')).toBe(246);
  });

  it('grants nothing when paid at the end of the payment term', () => {
    expect(skontoCents(120000, INVOICE_DATE, '2026-11-04')).toBe(0);
  });
});
