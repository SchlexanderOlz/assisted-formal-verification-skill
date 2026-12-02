import type { Weekday } from './types';

// All times are local wall-clock times of the salon, "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM".
// DST is handled at the API boundary, so plain calendar arithmetic is enough here.

function parseDay(day: string): { y: number; m: number; d: number } {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) throw new Error(`invalid day: ${day}`);
  return { y: Number(match[1]), m: Number(match[2]), d: Number(match[3]) };
}

function parseDateTime(value: string): { day: string; minute: number } {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) throw new Error(`invalid date-time: ${value}`);
  return { day: match[1], minute: Number(match[2]) * 60 + Number(match[3]) };
}

/** Days since 1970-01-01 for a calendar day. */
function epochDay(day: string): number {
  const { y, m, d } = parseDay(day);
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000);
}

export function weekdayOf(day: string): Weekday {
  const { y, m, d } = parseDay(day);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay() as Weekday;
}

/** Minutes since local midnight of the date-time's own day. */
export function minuteOfDay(dateTime: string): number {
  return parseDateTime(dateTime).minute;
}

/** Minutes since 1970-01-01T00:00 (local wall clock). */
export function toEpochMinutes(dateTime: string): number {
  const { day, minute } = parseDateTime(dateTime);
  return epochDay(day) * 1440 + minute;
}

/**
 * Minutes from the start of `day` to `dateTime`.
 * Negative if `dateTime` lies before `day`, 1440 or more if it lies after it.
 */
export function minutesSinceDayStart(day: string, dateTime: string): number {
  return toEpochMinutes(dateTime) - epochDay(day) * 1440;
}

export function formatHHMM(minute: number): string {
  const h = Math.floor(minute / 60);
  const m = minute % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}
