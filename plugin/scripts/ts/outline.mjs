#!/usr/bin/env node
// TypeScript helpers for the lean-proof skill. Uses the host project's own `typescript` package.
//
//   node outline.mjs outline <file> --root <repo>          top-level functions with line ranges (JSON)
//   node outline.mjs strip <file> --root <repo>            the file with every body and initializer withheld
//   node outline.mjs callsites <name> --root <repo>        functions that call <name>, tests excluded (JSON)
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, relative, resolve } from 'node:path';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
const [cmd, target] = args;
const root = resolve(opt('root', process.cwd()));

let ts;
try {
  ts = createRequire(join(root, 'package.json'))('typescript');
} catch {
  console.error('lean-proof: the host project has no `typescript` package (npm i -D typescript); write the views by hand.');
  process.exit(3);
}

const parse = (file) =>
  ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
const line = (sf, pos) => sf.getLineAndCharacterOfPosition(pos).line + 1;
const isFn = (n) =>
  ts.isFunctionDeclaration(n) ||
  ts.isMethodDeclaration(n) ||
  ts.isConstructorDeclaration(n) ||
  ts.isGetAccessorDeclaration(n) ||
  ts.isSetAccessorDeclaration(n) ||
  ts.isFunctionExpression(n) ||
  ts.isArrowFunction(n);

function jsdoc(sf, node) {
  const ranges = ts.getLeadingCommentRanges(sf.getFullText(), node.getFullStart()) ?? [];
  return ranges
    .map((r) => sf.getFullText().slice(r.pos, r.end))
    .filter((c) => c.startsWith('/**'))
    .join('\n');
}

function fnName(node) {
  if (node.name && ts.isIdentifier(node.name)) return node.name.text;
  const p = node.parent;
  if (p && ts.isVariableDeclaration(p) && ts.isIdentifier(p.name)) return p.name.text;
  if (p && ts.isPropertyAssignment(p) && ts.isIdentifier(p.name)) return p.name.text;
  return '<anonymous>';
}

function outline(file) {
  const sf = parse(file);
  const out = [];
  const visit = (node, depth) => {
    if (isFn(node) && node.body && depth <= 2) {
      const mods = ts.canHaveModifiers(node) ? ts.getModifiers(node) ?? [] : [];
      const stmt = ts.isArrowFunction(node) || ts.isFunctionExpression(node) ? node.parent?.parent?.parent : node;
      const exported =
        mods.some((m) => m.kind === ts.SyntaxKind.ExportKeyword) ||
        (stmt && ts.canHaveModifiers(stmt) && (ts.getModifiers(stmt) ?? []).some((m) => m.kind === ts.SyntaxKind.ExportKeyword));
      out.push({
        name: fnName(node),
        async: mods.some((m) => m.kind === ts.SyntaxKind.AsyncKeyword),
        exported: Boolean(exported),
        lines: `${line(sf, node.getStart(sf))}-${line(sf, node.end)}`,
        body_lines: `${line(sf, node.body.getStart(sf))}-${line(sf, node.body.end)}`,
        params: node.parameters.map((p) => p.getText(sf)),
        returns: node.type ? node.type.getText(sf) : null,
        jsdoc: jsdoc(sf, ts.isArrowFunction(node) || ts.isFunctionExpression(node) ? node.parent.parent.parent ?? node : node) || null,
      });
      return;
    }
    ts.forEachChild(node, (c) => visit(c, depth + 1));
  };
  ts.forEachChild(sf, (c) => visit(c, 0));
  return out;
}

function strip(file) {
  const sf = parse(file);
  const text = sf.getFullText();
  const edits = [];
  const visit = (node) => {
    if (isFn(node) && node.body) {
      edits.push([node.body.getStart(sf), node.body.end, ts.isBlock(node.body) ? '{ /* body withheld */ }' : '/* body withheld */']);
      return;
    }
    if ((ts.isVariableDeclaration(node) || ts.isPropertyDeclaration(node)) && node.initializer) {
      const init = node.initializer;
      if (!ts.isArrowFunction(init) && !ts.isFunctionExpression(init)) {
        edits.push([init.getStart(sf), init.end, '/* value withheld */']);
        return;
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  edits.sort((a, b) => b[0] - a[0]);
  let out = text;
  for (const [start, end, repl] of edits) out = out.slice(0, start) + repl + out.slice(end);
  return out;
}

const SKIP_DIRS = new Set(['node_modules', '.git', '.lean-proof', 'dist', 'build', 'target', 'verification', 'coverage', '.stryker-tmp', 'reports']);
const isTest = (p) => /(^|\/)(test|tests|__tests__)\//.test(p) || /\.(test|spec)\.[cm]?tsx?$/.test(p);

function* tsFiles(dir) {
  for (const name of readdirSync(dir)) {
    if (SKIP_DIRS.has(name)) continue;
    const p = join(dir, name);
    const st = statSync(p);
    if (st.isDirectory()) yield* tsFiles(p);
    else if (/\.[cm]?tsx?$/.test(name) && !name.endsWith('.d.ts')) yield p;
  }
}

function callsites(name) {
  const out = [];
  for (const file of tsFiles(root)) {
    const relPath = relative(root, file);
    if (isTest(relPath)) continue;
    const sf = parse(file);
    const seen = new Set();
    const visit = (node) => {
      if (ts.isCallExpression(node)) {
        const e = node.expression;
        const called = ts.isIdentifier(e) ? e.text : ts.isPropertyAccessExpression(e) ? e.name.text : null;
        if (called === name) {
          let fn = node.parent;
          while (fn && !isFn(fn)) fn = fn.parent;
          const caller = fn ? fnName(fn) : '<module>';
          const start = fn ? fn.getStart(sf) : node.getStart(sf);
          const end = fn ? fn.end : node.end;
          const key = `${caller}:${start}`;
          if (!seen.has(key)) {
            seen.add(key);
            out.push({ file: relPath, function: caller, lines: `${line(sf, start)}-${line(sf, end)}` });
          }
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
  return out;
}

if (cmd === 'outline') process.stdout.write(`${JSON.stringify(outline(resolve(target)), null, 2)}\n`);
else if (cmd === 'strip') process.stdout.write(strip(resolve(target)));
else if (cmd === 'callsites') process.stdout.write(`${JSON.stringify(callsites(target), null, 2)}\n`);
else {
  console.error('usage: outline.mjs outline|strip <file> --root <repo> | callsites <name> --root <repo>');
  process.exit(2);
}
