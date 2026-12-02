import type { Client, Invoice, TimeEntry } from './types';

/** Repository interface. Production uses SQLite; tests use `InMemoryRepo`. */
export interface Repo {
  getClient(id: string): Promise<Client | undefined>;
  /** Time entries of the client dated in `month` ("YYYY-MM"), in the order they were recorded. */
  timeEntries(clientId: string, month: string): Promise<TimeEntry[]>;
  getInvoice(id: string): Promise<Invoice | undefined>;
  /** All invoices of the client, paid or open. */
  invoicesForClient(clientId: string): Promise<Invoice[]>;
}

export interface RepoSeed {
  clients: Client[];
  timeEntries: TimeEntry[];
  invoices?: Invoice[];
}

export class InMemoryRepo implements Repo {
  private readonly seed: RepoSeed;

  constructor(seed: RepoSeed) {
    this.seed = seed;
  }

  async getClient(id: string): Promise<Client | undefined> {
    return this.seed.clients.find((c) => c.id === id);
  }

  async timeEntries(clientId: string, month: string): Promise<TimeEntry[]> {
    return this.seed.timeEntries.filter((e) => e.clientId === clientId && e.date.startsWith(`${month}-`));
  }

  async getInvoice(id: string): Promise<Invoice | undefined> {
    return (this.seed.invoices ?? []).find((i) => i.id === id);
  }

  async invoicesForClient(clientId: string): Promise<Invoice[]> {
    return (this.seed.invoices ?? []).filter((i) => i.clientId === clientId);
  }
}
