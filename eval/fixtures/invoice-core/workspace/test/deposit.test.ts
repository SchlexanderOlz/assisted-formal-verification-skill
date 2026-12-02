import { describe, expect, it } from 'vitest';
import { depositForQuote } from '../src/billing/deposit';

describe('depositForQuote', () => {
  it('asks no deposit for small jobs', () => {
    expect(depositForQuote(150000)).toBe(0);
  });

  it('asks 30 % from 2.000 €', () => {
    expect(depositForQuote(200000)).toBe(60000);
  });

  it('asks 50 % from 10.000 €', () => {
    expect(depositForQuote(1200000)).toBe(600000);
  });

  it('rounds the deposit to whole euros', () => {
    expect(depositForQuote(345678)).toBe(103700);
  });
});
