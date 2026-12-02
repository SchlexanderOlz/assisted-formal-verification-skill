# Engineering rules

- Money is integer cents. Amounts are net unless the name says gross (`grossCents`).
- Durations are integer minutes. Days are `YYYY-MM-DD`, months `YYYY-MM`, both local calendar
  days of the business (Europe/Vienna); billing never needs a time of day.
- Rounding to whole cents is half up unless a billing rule says otherwise.
- Business logic lives in `src/billing/` and is covered by unit tests (vitest).
- HTTP handlers in `src/routes/` stay thin; all data access goes through `Repo` (`src/repo.ts`).
