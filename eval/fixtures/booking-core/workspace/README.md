# salon-booking

Backend logic of the salon's online booking page.

- `src/booking/slots.ts`: free appointment slots for a staff member and a service
- `src/booking/fees.ts`: cancellation fees
- `src/booking/pricing.ts`: final prices incl. loyalty discount
- `src/routes/*`: HTTP handlers (thin)
- `src/db.ts`: repository interface plus the in-memory implementation used by tests

Product rules live in `docs/`, decisions in `vault/decisions/`, engineering rules in `rules/`,
the terms (AGB) in `legal/`, and a snapshot of the public booking page in `site/`.

Run the tests with `npm test`.
