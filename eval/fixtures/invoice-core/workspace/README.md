# consulting-billing

Billing backend of Kerschbaumer IT e.U., a one-person IT consultancy in Graz (web development,
maintenance and IT support for small businesses).

- `src/billing/lines.ts`: lines of the monthly invoice, from the time recorded for a client
- `src/billing/skonto.ts`: early-payment discount (Skonto) when a payment is booked
- `src/billing/deposit.ts`: deposit invoices for accepted project quotes
- `src/routes/*`: HTTP handlers (thin)
- `src/repo.ts`: repository interface plus the in-memory implementation used by tests
- `src/dates.ts`, `src/money.ts`: calendar days and VAT

The billing rules live in `docs/` (German), decisions in `vault/decisions/`, engineering rules
in `rules/`, the terms (AGB) in `legal/`, and snapshots of pages of the public website in `site/`.

Run the tests with `npm test`, the type check with `npm run typecheck`.
