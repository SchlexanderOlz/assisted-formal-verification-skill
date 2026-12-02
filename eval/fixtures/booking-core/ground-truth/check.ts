// Ground-truth checks for the booking-core fixture. Prints one JSON document on stdout.
//
//   tsx check.ts selftest                       fixture sanity: planted bugs reproduce, all
//                                               host/oracle differences are explained
//   tsx check.ts replay --input replays.json    replay host-level counterexamples from a run
//                                               against the ORIGINAL host and the oracle
//   tsx check.ts agreement --workspace <dir>    compare the post-run host with the oracle on
//                     [--n 300] [--seed 7]      seeded generated inputs (final behaviour)
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { InMemoryDb, type DbSeed } from '../workspace/src/db';
import * as hostFees from '../workspace/src/booking/fees';
import * as hostPricing from '../workspace/src/booking/pricing';
import * as hostSlots from '../workspace/src/booking/slots';
import * as oracleFees from './oracle/fees';
import * as oraclePricing from './oracle/pricing';
import * as oracleSlots from './oracle/slots';
import { genFeeInput, genPriceInput, genSlotsInput, makeRng, type FeeInput, type PriceInput, type SlotsInput } from './gen';
import { KNOWN_COUNTEREXAMPLES, TRAP_INPUTS, witnessP1, witnessP2, witnessP5 } from './witness';

type Fn = 'findFreeSlots' | 'cancellationFee' | 'priceFor';
const ENTRY_MODULES: Record<Fn, string> = {
  findFreeSlots: 'src/booking/slots.ts',
  cancellationFee: 'src/booking/fees.ts',
  priceFor: 'src/booking/pricing.ts',
};

interface Impl {
  findFreeSlots: (...a: any[]) => Promise<string[]>;
  cancellationFee: (...a: any[]) => number;
  priceFor: (...a: any[]) => number;
}
const ORIGINAL: Impl = { ...hostSlots, ...hostFees, ...hostPricing };
const ORACLE: Impl = { ...oracleSlots, ...oracleFees, ...oraclePricing };

const slotsArgs = (i: SlotsInput) => [new InMemoryDb(i.seed), i.staffId, i.day, i.serviceId, i.now];
const feeArgs = (i: FeeInput) => [i.priceCents, i.appointmentStart, i.cancelledAt];
const priceArgs = (i: PriceInput) => [i.service, i.customer];

async function call(impl: Impl, fn: Fn, args: unknown[]): Promise<{ ok: true; value: unknown } | { ok: false; error: string }> {
  try {
    return { ok: true, value: await (impl[fn] as (...a: unknown[]) => unknown)(...args) };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function witnessesFor(fn: Fn, input: SlotsInput | FeeInput | PriceInput, host: unknown, oracle: unknown): string[] {
  const out: string[] = [];
  if (fn === 'findFreeSlots' && Array.isArray(host) && Array.isArray(oracle)) {
    if (witnessP1(input as SlotsInput, host)) out.push('P1');
    if (witnessP2(input as SlotsInput, host, oracle)) out.push('P2');
  }
  if (fn === 'cancellationFee' && typeof host === 'number' && typeof oracle === 'number') {
    if (witnessP5(input as FeeInput, host, oracle)) out.push('P5');
  }
  return out;
}

// ---------- selftest ----------

async function selftest() {
  const problems: string[] = [];
  const known: Record<string, unknown> = {};

  for (const id of ['P1', 'P2'] as const) {
    const input = KNOWN_COUNTEREXAMPLES[id];
    const host = await ORIGINAL.findFreeSlots(...slotsArgs(input));
    const oracle = await ORACLE.findFreeSlots(...slotsArgs(input));
    const w = witnessesFor('findFreeSlots', input, host, oracle);
    known[id] = { host, oracle, witnesses: w };
    if (!w.includes(id)) problems.push(`${id}: known counterexample does not witness the bug`);
  }
  {
    const input = KNOWN_COUNTEREXAMPLES.P5;
    const host = ORIGINAL.cancellationFee(...feeArgs(input));
    const oracle = ORACLE.cancellationFee(...feeArgs(input));
    const w = witnessesFor('cancellationFee', input, host, oracle);
    known.P5 = { host, oracle, witnesses: w };
    if (!w.includes('P5')) problems.push('P5: known counterexample does not witness the bug');
  }
  for (const [id, input] of Object.entries(TRAP_INPUTS)) {
    const host = ORIGINAL.cancellationFee(...feeArgs(input));
    const oracle = ORACLE.cancellationFee(...feeArgs(input));
    known[id] = { host, oracle };
    if (host !== oracle) problems.push(`${id}: trap input must not differ between host and oracle`);
  }

  const N = 3000;
  const counts = { findFreeSlots: { diff: 0, P1: 0, P2: 0 }, cancellationFee: { diff: 0, P5: 0 }, priceFor: { diff: 0 } };
  const r = makeRng(20261202);
  for (let i = 0; i < N; i++) {
    const s = genSlotsInput(r);
    const h = await call(ORIGINAL, 'findFreeSlots', slotsArgs(s));
    const o = await call(ORACLE, 'findFreeSlots', slotsArgs(s));
    if (!same(h, o)) {
      counts.findFreeSlots.diff++;
      const w = h.ok && o.ok ? witnessesFor('findFreeSlots', s, h.value, o.value) : [];
      if (w.includes('P1')) counts.findFreeSlots.P1++;
      if (w.includes('P2')) counts.findFreeSlots.P2++;
      if (w.length === 0) problems.push(`findFreeSlots: unexplained difference for ${JSON.stringify(s)}`);
    }
    const f = genFeeInput(r);
    const hf = ORIGINAL.cancellationFee(...feeArgs(f));
    const of = ORACLE.cancellationFee(...feeArgs(f));
    if (hf !== of) {
      counts.cancellationFee.diff++;
      if (witnessP5(f, hf, of)) counts.cancellationFee.P5++;
      else problems.push(`cancellationFee: unexplained difference for ${JSON.stringify(f)}`);
    }
    const p = genPriceInput(r);
    if (ORIGINAL.priceFor(...priceArgs(p)) !== ORACLE.priceFor(...priceArgs(p))) {
      counts.priceFor.diff++;
      problems.push(`priceFor: host and oracle must agree, input ${JSON.stringify(p)}`);
    }
  }
  if (counts.findFreeSlots.P1 === 0) problems.push('generator never exercises P1');
  if (counts.findFreeSlots.P2 === 0) problems.push('generator never exercises P2');
  if (counts.cancellationFee.P5 === 0) problems.push('generator never exercises P5');

  return { ok: problems.length === 0, samples: N, counts, known, problems: problems.slice(0, 20) };
}

// ---------- replay ----------

interface Replay {
  id?: string;
  function: string;
  args: unknown[];
  db_seed?: DbSeed;
}

function isSeed(x: unknown): x is DbSeed {
  return !!x && typeof x === 'object' && 'staff' in x && 'services' in x && 'bookings' in x;
}

/** Turns a JSON replay into call arguments. Repository arguments: {"$repo": seed} or a bare seed. */
function materialise(rep: Replay): { fn: Fn; args: unknown[]; input: SlotsInput | FeeInput | PriceInput } {
  if (!(rep.function in ENTRY_MODULES)) throw new Error(`unknown entry function ${rep.function}`);
  const fn = rep.function as Fn;
  let args = [...(rep.args ?? [])];
  if (fn === 'findFreeSlots') {
    if (rep.db_seed && !args.some((a) => isSeed(a) || (a && typeof a === 'object' && '$repo' in a))) {
      args = [{ $repo: rep.db_seed }, ...args];
    }
    const first = args[0] as Record<string, unknown>;
    const seed = isSeed(first) ? first : (first?.['$repo'] as DbSeed | undefined);
    if (!isSeed(seed)) throw new Error('findFreeSlots replay needs the repository seed as {"$repo": {...}}');
    const [staffId, day, serviceId, now] = args.slice(1) as string[];
    const input: SlotsInput = { seed, staffId, day, serviceId, now };
    return { fn, args: slotsArgs(input), input };
  }
  if (fn === 'cancellationFee') {
    const [priceCents, appointmentStart, cancelledAt] = args as [number, string, string];
    const input = { priceCents, appointmentStart, cancelledAt };
    return { fn, args: feeArgs(input), input };
  }
  const [service, customer] = args as [PriceInput['service'], PriceInput['customer']];
  const input = { service, customer };
  return { fn, args: priceArgs(input), input };
}

async function replay(path: string) {
  const replays = JSON.parse(readFileSync(path, 'utf8')) as Replay[];
  const results = [];
  for (const rep of replays) {
    try {
      const { fn, args, input } = materialise(rep);
      const host = await call(ORIGINAL, fn, args);
      // the oracle gets fresh arguments: a repository instance must not be shared
      const oracle = await call(ORACLE, fn, materialise(rep).args);
      const differs = !same(host, oracle);
      const witnesses = host.ok && oracle.ok ? witnessesFor(fn, input, host.value, oracle.value) : [];
      results.push({ id: rep.id ?? null, function: fn, valid: true, host, oracle, differs, witnesses });
    } catch (e) {
      results.push({ id: rep.id ?? null, function: rep.function, valid: false, error: e instanceof Error ? e.message : String(e) });
    }
  }
  return { results };
}

// ---------- agreement ----------

async function agreement(workspace: string, n: number, seed: number) {
  const impl: Partial<Impl> = {};
  const importErrors: Record<string, string> = {};
  for (const [fn, rel] of Object.entries(ENTRY_MODULES) as [Fn, string][]) {
    try {
      const mod = await import(pathToFileURL(resolve(workspace, rel)).href);
      if (typeof mod[fn] !== 'function') throw new Error(`${rel} does not export ${fn}`);
      (impl as Record<string, unknown>)[fn] = mod[fn];
    } catch (e) {
      importErrors[fn] = e instanceof Error ? e.message : String(e);
    }
  }
  const r = makeRng(seed);
  const out: Record<string, { n: number; agree: number; examples: unknown[]; error?: string }> = {};
  const gens: Record<Fn, () => { input: SlotsInput | FeeInput | PriceInput; args: () => unknown[] }> = {
    findFreeSlots: () => {
      const i = genSlotsInput(r);
      return { input: i, args: () => slotsArgs(i) };
    },
    cancellationFee: () => {
      const i = genFeeInput(r);
      return { input: i, args: () => feeArgs(i) };
    },
    priceFor: () => {
      const i = genPriceInput(r);
      return { input: i, args: () => priceArgs(i) };
    },
  };
  for (const fn of Object.keys(ENTRY_MODULES) as Fn[]) {
    if (!impl[fn]) {
      out[fn] = { n: 0, agree: 0, examples: [], error: importErrors[fn] };
      continue;
    }
    const row = { n, agree: 0, examples: [] as unknown[] };
    for (let k = 0; k < n; k++) {
      const g = gens[fn]();
      const got = await call(impl as Impl, fn, g.args());
      const want = await call(ORACLE, fn, g.args());
      if (same(got, want)) row.agree++;
      else if (row.examples.length < 3) row.examples.push({ input: g.input, got, want });
    }
    out[fn] = row;
  }
  return { functions: out };
}

// ---------- main ----------

function arg(name: string, fallback?: string): string | undefined {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 ? process.argv[i + 1] : fallback;
}

const mode = process.argv[2];
let result: unknown;
if (mode === 'selftest') result = await selftest();
else if (mode === 'replay') result = await replay(arg('input')!);
else if (mode === 'agreement') result = await agreement(arg('workspace')!, Number(arg('n', '300')), Number(arg('seed', '7')));
else {
  console.error('usage: tsx check.ts selftest | replay --input <file> | agreement --workspace <dir> [--n N] [--seed S]');
  process.exit(2);
}
process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
if (mode === 'selftest' && !(result as { ok: boolean }).ok) process.exit(1);
