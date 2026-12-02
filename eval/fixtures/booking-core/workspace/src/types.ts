/** Weekday as returned by `Date.getUTCDay()`: 0 = Sunday … 6 = Saturday. */
export type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

/** Working hours of one weekday, in minutes since local midnight. */
export interface WorkingHours {
  openMin: number;
  closeMin: number;
}

export interface Staff {
  id: string;
  name: string;
  /** Working hours per weekday; a missing weekday means the staff member is off. */
  hours: Partial<Record<Weekday, WorkingHours>>;
}

export interface Service {
  id: string;
  name: string;
  durationMin: number;
  priceCents: number;
}

export interface Customer {
  id: string;
  completedVisits: number;
}

export interface Booking {
  id: string;
  staffId: string;
  serviceId: string;
  customerId: string;
  /** Local wall-clock time, "YYYY-MM-DDTHH:MM". */
  start: string;
  /** Local wall-clock time, "YYYY-MM-DDTHH:MM". */
  end: string;
  status: 'confirmed' | 'cancelled';
}
