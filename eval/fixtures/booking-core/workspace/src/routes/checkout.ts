import type { Customer, Service } from '../types';
import { priceFor } from '../booking/pricing';

/** Builds the price summary shown before the customer confirms a booking. */
export function checkoutSummary(service: Service, customer: Customer): { service: string; priceCents: number } {
  return { service: service.name, priceCents: priceFor(service, customer) };
}
