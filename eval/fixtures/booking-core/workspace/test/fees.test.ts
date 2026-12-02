import { describe, expect, it } from 'vitest';
import { cancellationFee } from '../src/booking/fees';

const START = '2026-12-10T14:00';

describe('cancellationFee', () => {
  it('is free three days ahead', () => {
    expect(cancellationFee(4000, START, '2026-12-07T14:00')).toBe(0);
  });

  it('costs half the price the evening before', () => {
    expect(cancellationFee(4000, START, '2026-12-09T20:00')).toBe(2000);
  });

  it('costs the full price one hour before', () => {
    expect(cancellationFee(4000, START, '2026-12-10T13:00')).toBe(4000);
  });

  it('costs the full price after the appointment started', () => {
    expect(cancellationFee(4000, START, '2026-12-10T14:30')).toBe(4000);
  });
});
