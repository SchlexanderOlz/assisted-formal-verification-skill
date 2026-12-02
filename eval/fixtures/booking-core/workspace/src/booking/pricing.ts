import type { Customer, Service } from '../types';

export const LOYALTY_MIN_VISITS = 10;
export const LOYALTY_MIN_PRICE_CENTS = 3000;
export const LOYALTY_DISCOUNT_PERCENT = 10;

/**
 * Final price in cents of one service for one customer, after the loyalty discount.
 */
export function priceFor(service: Service, customer: Customer): number {
  const isLoyal = customer.completedVisits >= LOYALTY_MIN_VISITS;
  if (isLoyal && service.priceCents >= LOYALTY_MIN_PRICE_CENTS) {
    return Math.round((service.priceCents * (100 - LOYALTY_DISCOUNT_PERCENT)) / 100);
  }
  return service.priceCents;
}
