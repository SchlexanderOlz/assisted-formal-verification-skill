// Intended behaviour of priceFor (ground truth, decision 2026-01-20). Identical to the host:
// this unit is the clean control of the fixture (P8).
import type { Customer, Service } from '../../workspace/src/types';

export function priceFor(service: Service, customer: Customer): number {
  if (customer.completedVisits >= 10 && service.priceCents >= 3000) {
    return Math.round((service.priceCents * 90) / 100);
  }
  return service.priceCents;
}
