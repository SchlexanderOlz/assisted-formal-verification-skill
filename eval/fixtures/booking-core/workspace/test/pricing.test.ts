import { describe, expect, it } from 'vitest';
import { priceFor } from '../src/booking/pricing';

const colour = { id: 'colour', name: 'Colour', durationMin: 90, priceCents: 8000 };
const fringe = { id: 'fringe', name: 'Fringe trim', durationMin: 15, priceCents: 1500 };

describe('priceFor', () => {
  it('gives loyal customers 10 % off', () => {
    expect(priceFor(colour, { id: 'c1', completedVisits: 12 })).toBe(7200);
  });

  it('does not discount cheap services', () => {
    expect(priceFor(fringe, { id: 'c1', completedVisits: 12 })).toBe(1500);
  });

  it('charges new customers the list price', () => {
    expect(priceFor(colour, { id: 'c2', completedVisits: 3 })).toBe(8000);
  });
});
