// Calendar days of the business (Europe/Vienna), "YYYY-MM-DD". Billing only ever counts whole
// days, so plain calendar arithmetic is enough here.

function parseDay(day: string): { y: number; m: number; d: number } {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) throw new Error(`invalid day: ${day}`);
  return { y: Number(match[1]), m: Number(match[2]), d: Number(match[3]) };
}

/** Days since 1970-01-01. */
export function epochDay(day: string): number {
  const { y, m, d } = parseDay(day);
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000);
}

/** Calendar days from `from` to `to`; negative if `to` lies before `from`. */
export function daysBetween(from: string, to: string): number {
  return epochDay(to) - epochDay(from);
}

/** The day `n` calendar days after `day`. */
export function addDays(day: string, n: number): string {
  return new Date((epochDay(day) + n) * 86_400_000).toISOString().slice(0, 10);
}
