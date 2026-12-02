/** Kind of a time entry: `travel` is the way to and from an on-site appointment, `work` is everything else. */
export type EntryKind = 'work' | 'travel';

export interface Client {
  id: string;
  name: string;
  /** Agreed hourly rate in cents (net), if one was agreed. */
  hourlyRateCents?: number;
}

export interface TimeEntry {
  id: string;
  clientId: string;
  /** Calendar day the time was spent, "YYYY-MM-DD". */
  date: string;
  /** Recorded duration in whole minutes (at least 1). */
  minutes: number;
  kind: EntryKind;
  /** Internal time (own administration, training) is recorded with `billable: false`. */
  billable: boolean;
  note: string;
}

/** One line of a monthly invoice. */
export interface InvoiceLine {
  entryId: string;
  date: string;
  kind: EntryKind;
  text: string;
  /** Minutes that are invoiced. */
  minutes: number;
  /** Net amount in cents. */
  amountCents: number;
}

export interface Invoice {
  id: string;
  clientId: string;
  /** Invoice date, "YYYY-MM-DD". */
  date: string;
  /** Last day of the payment term, "YYYY-MM-DD". */
  dueDate: string;
  netCents: number;
  vatCents: number;
  grossCents: number;
  /** Day the invoice was paid in full; missing while it is open. */
  paidOn?: string;
}

export interface InvoiceDraft {
  clientId: string;
  date: string;
  dueDate: string;
  lines: InvoiceLine[];
  netCents: number;
  vatCents: number;
  grossCents: number;
}

export interface PaymentBooking {
  invoiceId: string;
  paidOn: string;
  amountCents: number;
  discountCents: number;
  /** True if payment and discount together cover the invoice total. */
  settled: boolean;
}

export interface Quote {
  id: string;
  clientId: string;
  title: string;
  /** Quote total in cents (net). */
  netCents: number;
}

export interface DepositInvoiceDraft {
  quoteId: string;
  date: string;
  netCents: number;
  vatCents: number;
  grossCents: number;
}
