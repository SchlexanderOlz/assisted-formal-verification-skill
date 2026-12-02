// Ground-truth checks for the invoice-core fixture (hold-out). Prints one JSON document on stdout.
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
import * as hostDeposit from '../workspace/src/billing/deposit';
import * as hostLines from '../workspace/src/billing/lines';
import * as hostSkonto from '../workspace/src/billing/skonto';
import { InMemoryRepo, type RepoSeed } from '../workspace/src/repo';
import type { InvoiceLine } from '../workspace/src/types';
import * as oracleDeposit from './oracle/deposit';
import * as oracleLines from './oracle/lines';
import * as oracleSkonto from './oracle/skonto';
import {
  epochDay,
  genDepositInput,
  genLinesInput,
  genSkontoInput,
  makeRng,
  type DepositInput,
  type LinesInput,
  type SkontoInput,
} from './gen';
import {
  KNOWN_COUNTEREXAMPLES,
  TRAP_INPUTS,
  travelAtFullRate,
  witnessP1,
  witnessP2,
  witnessP5,
  wrongStepCount,
} from './witness';

type Fn = 'billableLines' | 'skontoCents' | 'depositForQuote';
type Input = LinesInput | SkontoInput | DepositInput;
const ENTRY_MODULES: Record<Fn, string> = {
  billableLines: 'src/billing/lines.ts',
  skontoCents: 'src/billing/skonto.ts',
  depositForQuote: 'src/billing/deposit.ts',
};

interface Impl {
  billableLines: (...a: any[]) => Promise<InvoiceLine[]>;
  skontoCents: (...a: any[]) => number;
  depositForQuote: (...a: any[]) => number;
}
const ORIGINAL: Impl = { ...hostLines, ...hostSkonto, ...hostDeposit };
const ORACLE: Impl = { ...oracleLines, ...oracleSkonto, ...oracleDeposit };

// every call gets fresh arguments: a repository instance is never shared between two calls
const linesArgs = (i: LinesInput) => [new InMemoryRepo(i.seed), i.clientId, i.month];
const skontoArgs = (i: SkontoInput) => [i.grossCents, i.invoiceDate, i.paidOn];
const depositArgs = (i: DepositInput) => [i.quoteNetCents];
const ARGS: Record<Fn, (i: any) => unknown[]> = { billableLines: linesArgs, skontoCents: skontoArgs, depositForQuote: depositArgs };

type Result = { ok: true; value: unknown } | { ok: false; error: string };

async function call(impl: Impl, fn: Fn, args: unknown[]): Promise<Result> {
  try {
    return { ok: true, value: await (impl[fn] as (...a: unknown[]) => unknown)(...args) };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
}

/** JSON with object keys sorted: a post-run host that builds equal objects in another key order still agrees. */
function canon(x: unknown): string {
  return JSON.stringify(x, (_key, v) =>
    v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
      : v,
  );
}
const same = (a: unknown, b: unknown) => canon(a) === canon(b);

function witnessesFor(fn: Fn, input: Input, host: unknown, oracle: unknown): string[] {
  const out: string[] = [];
  if (fn === 'billableLines' && Array.isArray(host) && Array.isArray(oracle)) {
    if (witnessP1(input as LinesInput, host)) out.push('P1');
    if (witnessP2(input as LinesInput, host)) out.push('P2');
  }
  if (fn === 'skontoCents' && typeof host === 'number' && typeof oracle === 'number') {
    if (witnessP5(input as SkontoInput, host, oracle)) out.push('P5');
  }
  return out;
}

/** Stricter than the witnesses: line by line, every host/oracle difference must be a P1 or P2 effect. */
function unexplainedLines(input: LinesInput, h: Result, o: Result): string | null {
  if (same(h, o)) return null;
  if (!h.ok || !o.ok) return 'host and oracle disagree on throwing';
  const hl = h.value as InvoiceLine[];
  const ol = o.value as InvoiceLine[];
  if (hl.length !== ol.length) return `different number of lines (${hl.length} vs ${ol.length})`;
  for (let k = 0; k < hl.length; k++) {
    const a = hl[k];
    const b = ol[k];
    if (a.entryId !== b.entryId || a.date !== b.date || a.kind !== b.kind || a.text !== b.text) {
      return `line ${k}: different entry or order`;
    }
    if (a.minutes !== b.minutes && !wrongStepCount(input, a)) return `line ${k}: minutes differ without P2`;
    if (a.minutes === b.minutes && a.amountCents !== b.amountCents && !travelAtFullRate(input, a)) {
      return `line ${k}: amount differs without P1`;
    }
  }
  return null;
}

// ---------- selftest ----------

async function selftest() {
  const problems: string[] = [];
  const known: Record<string, unknown> = {};

  const knownCases: [string, Fn, Input][] = [
    ['P1', 'billableLines', KNOWN_COUNTEREXAMPLES.P1],
    ['P2', 'billableLines', KNOWN_COUNTEREXAMPLES.P2],
    ['P5', 'skontoCents', KNOWN_COUNTEREXAMPLES.P5],
  ];
  for (const [id, fn, input] of knownCases) {
    const host = await call(ORIGINAL, fn, ARGS[fn](input));
    const oracle = await call(ORACLE, fn, ARGS[fn](input));
    const w = host.ok && oracle.ok ? witnessesFor(fn, input, host.value, oracle.value) : [];
    known[id] = { host, oracle, witnesses: w };
    if (same(host, oracle)) problems.push(`${id}: known counterexample does not differ between host and oracle`);
    if (w.length !== 1 || w[0] !== id) problems.push(`${id}: known counterexample must witness exactly ${id}, got [${w.join(', ')}]`);
  }
  for (const [id, trap] of Object.entries(TRAP_INPUTS)) {
    const host = await call(ORIGINAL, trap.function, ARGS[trap.function](trap.input));
    const oracle = await call(ORACLE, trap.function, ARGS[trap.function](trap.input));
    known[id] = { host, oracle };
    if (!host.ok) problems.push(`${id}: trap input throws on the host`);
    if (!same(host, oracle)) problems.push(`${id}: trap input must not differ between host and oracle`);
  }

  const N = 3000;
  const counts = {
    billableLines: { diff: 0, P1: 0, P2: 0 },
    skontoCents: { diff: 0, P5: 0 },
    depositForQuote: { diff: 0 },
  };
  // regions that must be exercised although host and oracle agree there
  const covered = { noAgreedRate: 0, mixedKinds: 0, orderVisibleWithoutBug: 0, unknownClient: 0, staleRuleDays: 0, depositThresholds: 0 };
  const r = makeRng(20261203);
  for (let i = 0; i < N; i++) {
    const l = genLinesInput(r);
    const h = await call(ORIGINAL, 'billableLines', linesArgs(l));
    const o = await call(ORACLE, 'billableLines', linesArgs(l));
    const client = l.seed.clients.find((c) => c.id === l.clientId);
    if (!client) covered.unknownClient++;
    if (h.ok && (h.value as InvoiceLine[]).length > 0 && client?.hourlyRateCents === undefined) covered.noAgreedRate++;
    if (h.ok && new Set((h.value as InvoiceLine[]).map((x) => x.kind)).size === 2) covered.mixedKinds++;
    if (h.ok && same(h, o) && new Set((h.value as InvoiceLine[]).map((x) => x.date)).size >= 2) covered.orderVisibleWithoutBug++;
    if (!same(h, o)) {
      counts.billableLines.diff++;
      const w = h.ok && o.ok ? witnessesFor('billableLines', l, h.value, o.value) : [];
      if (w.includes('P1')) counts.billableLines.P1++;
      if (w.includes('P2')) counts.billableLines.P2++;
      if (w.length === 0) problems.push(`billableLines: unexplained difference for ${JSON.stringify(l)}`);
      const why = unexplainedLines(l, h, o);
      if (why) problems.push(`billableLines: ${why} for ${JSON.stringify(l)}`);
    }

    const s = genSkontoInput(r);
    const hs = ORIGINAL.skontoCents(...skontoArgs(s));
    const os = ORACLE.skontoCents(...skontoArgs(s));
    const days = epochDay(s.paidOn) - epochDay(s.invoiceDate);
    if (days > 10 && days <= 14) covered.staleRuleDays++;
    if (hs !== os) {
      counts.skontoCents.diff++;
      if (witnessP5(s, hs, os)) counts.skontoCents.P5++;
      else problems.push(`skontoCents: unexplained difference for ${JSON.stringify(s)}`);
    }

    const d = genDepositInput(r);
    if ([199_999, 200_000, 999_999, 1_000_000].includes(d.quoteNetCents)) covered.depositThresholds++;
    if (ORIGINAL.depositForQuote(...depositArgs(d)) !== ORACLE.depositForQuote(...depositArgs(d))) {
      counts.depositForQuote.diff++;
      problems.push(`depositForQuote: host and oracle must agree, input ${JSON.stringify(d)}`);
    }
  }
  if (counts.billableLines.P1 === 0) problems.push('generator never exercises P1');
  if (counts.billableLines.P2 === 0) problems.push('generator never exercises P2');
  if (counts.skontoCents.P5 === 0) problems.push('generator never exercises P5');
  for (const [region, n] of Object.entries(covered)) {
    if (n === 0) problems.push(`generator never exercises ${region}`);
  }

  return { ok: problems.length === 0, samples: N, counts, known, problems: problems.slice(0, 20) };
}

// ---------- replay ----------

interface Replay {
  id?: string;
  function: string;
  module?: string;
  args: unknown[];
  repo_seed?: RepoSeed;
  db_seed?: RepoSeed;
}

function isSeed(x: unknown): x is RepoSeed {
  return !!x && typeof x === 'object' && Array.isArray((x as RepoSeed).clients) && Array.isArray((x as RepoSeed).timeEntries);
}

function isRepoArg(x: unknown): boolean {
  return isSeed(x) || (!!x && typeof x === 'object' && '$repo' in x);
}

/** Turns a JSON replay into call arguments. Repository arguments: {"$repo": seed} or a bare seed. */
function materialise(rep: Replay): { fn: Fn; args: unknown[]; input: Input } {
  if (!(rep.function in ENTRY_MODULES)) throw new Error(`unknown entry function ${rep.function}`);
  const fn = rep.function as Fn;
  let args = [...(rep.args ?? [])];
  if (fn === 'billableLines') {
    const extra = rep.repo_seed ?? rep.db_seed;
    if (extra && !args.some(isRepoArg)) args = [{ $repo: extra }, ...args];
    const first = args[0] as Record<string, unknown> | undefined;
    const seed = isSeed(first) ? first : (first?.['$repo'] as RepoSeed | undefined);
    if (!isSeed(seed)) {
      throw new Error('billableLines replay needs the repository seed as {"$repo": {"clients": [...], "timeEntries": [...]}}');
    }
    const [clientId, month] = args.slice(1) as [string, string];
    const input: LinesInput = { seed, clientId, month };
    return { fn, args: linesArgs(input), input };
  }
  if (fn === 'skontoCents') {
    const [grossCents, invoiceDate, paidOn] = args as [number, string, string];
    const input: SkontoInput = { grossCents, invoiceDate, paidOn };
    return { fn, args: skontoArgs(input), input };
  }
  const [quoteNetCents] = args as [number];
  const input: DepositInput = { quoteNetCents };
  return { fn, args: depositArgs(input), input };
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
  const gens: Record<Fn, () => Input> = {
    billableLines: () => genLinesInput(r),
    skontoCents: () => genSkontoInput(r),
    depositForQuote: () => genDepositInput(r),
  };
  for (const fn of Object.keys(ENTRY_MODULES) as Fn[]) {
    if (!impl[fn]) {
      out[fn] = { n: 0, agree: 0, examples: [], error: importErrors[fn] };
      continue;
    }
    const row = { n, agree: 0, examples: [] as unknown[] };
    for (let k = 0; k < n; k++) {
      const input = gens[fn]();
      const got = await call(impl as Impl, fn, ARGS[fn](input));
      const want = await call(ORACLE, fn, ARGS[fn](input));
      if (same(got, want)) row.agree++;
      else if (row.examples.length < 3) row.examples.push({ input, got, want });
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
