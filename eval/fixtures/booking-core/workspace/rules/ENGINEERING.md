# Engineering rules

- All times are local wall-clock times of the salon (Europe/Vienna), formatted
  `YYYY-MM-DD` / `YYYY-MM-DDTHH:MM`. DST is handled at the API boundary.
- Intervals are half-open: `[start, end)`.
- Money is integer cents. Never use floats for stored amounts.
- Domain logic lives in `src/booking/` and is covered by unit tests (vitest).
- HTTP handlers in `src/routes/` stay thin.
