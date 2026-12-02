import type { Booking, Customer, Service, Staff } from './types';

/** Repository interface. Production uses Postgres; tests use `InMemoryDb`. */
export interface Db {
  getStaff(id: string): Promise<Staff | undefined>;
  getService(id: string): Promise<Service | undefined>;
  getCustomer(id: string): Promise<Customer | undefined>;
  /** All bookings (any status) of the staff member that start on `day`. */
  bookingsForStaffOnDay(staffId: string, day: string): Promise<Booking[]>;
  isHoliday(day: string): Promise<boolean>;
}

export interface DbSeed {
  staff: Staff[];
  services: Service[];
  customers?: Customer[];
  bookings: Booking[];
  /** Public holidays, "YYYY-MM-DD". */
  holidays?: string[];
}

export class InMemoryDb implements Db {
  private readonly seed: DbSeed;

  constructor(seed: DbSeed) {
    this.seed = seed;
  }

  async getStaff(id: string): Promise<Staff | undefined> {
    return this.seed.staff.find((s) => s.id === id);
  }

  async getService(id: string): Promise<Service | undefined> {
    return this.seed.services.find((s) => s.id === id);
  }

  async getCustomer(id: string): Promise<Customer | undefined> {
    return (this.seed.customers ?? []).find((c) => c.id === id);
  }

  async bookingsForStaffOnDay(staffId: string, day: string): Promise<Booking[]> {
    return this.seed.bookings.filter((b) => b.staffId === staffId && b.start.startsWith(`${day}T`));
  }

  async isHoliday(day: string): Promise<boolean> {
    return (this.seed.holidays ?? []).includes(day);
  }
}
