# Toolchain reference

Every command and file below was run successfully on 2026-12-02 on Arch Linux x86_64 without
sudo. The install script and the Rust → Lean → `lake build` pipeline were then run twice more in
`ubuntu:24.04` containers, as a non-root user with `CI=true` and `GITHUB_PATH`/`GITHUB_ENV`
emulated. The second container run also simulated saving and restoring the CI cache. The
GitHub Actions YAML at the end has not been run on GitHub itself.

## Pins

All pins live in `${CLAUDE_PLUGIN_ROOT}/toolchain/versions.env` (in a host repo after `lp ci install`:
`verification/toolchain/versions.env`). Bump them together, from one Aeneas release.

| Component | Pin |
|---|---|
| Aeneas | release `nightly-2026.12.02-c5d8af8`, commit `c5d8af800186a98386e77be1528830d6c98de5f0` |
| Charon | `0.1.332`, commit `a38ba76f643c30419fc02f46a366b9c1bec48349` (Aeneas `charon-pin`) |
| Rust for charon-driver | `nightly-2026-11-25` with `rustc-dev,llvm-tools,rust-src,miri` |
| Lean | `leanprover/lean4:v4.36.0` |
| Mathlib | `v4.36.0` = `fc4f59e577feb1a4956671bc04ac18aaaf8cd842`, inherited from Aeneas |
| napi-rs | crates `napi 3` (3.16.3), `napi-derive 3` (3.7.2), `napi-build 2` (2.7.0); npm `@napi-rs/cli 3.11.1` |

Charon comes from the Aeneas tarball, not from a Charon release. The tarball ships `charon` and
`charon-driver` built at the charon-pin (`charon version` prints `0.1.332 (a38ba76f…)`). No
Charon nightly matches the pin: `nightly-2026.11.30` is 4 commits behind it and
`nightly-2026.12.01` is 26 commits ahead. Never pair Aeneas with a separately installed Charon,
because the LLBC format changes with every Charon version.

## Install

```bash
bash ${CLAUDE_PLUGIN_ROOT}/toolchain/install.sh   # cold: 2m17s on the dev box, 147–163 s in the Ubuntu container; re-run: ~1 s
. ${CLAUDE_PLUGIN_ROOT}/toolchain/env.sh        # puts lean, lake, elan, aeneas, charon on PATH
```

`install.sh` is idempotent and needs no sudo. It does five things:

1. Installs elan into `$ELAN_HOME` (default `~/.elan`) with the official `elan-init.sh -y
   --no-modify-path --default-toolchain none`, then runs `elan toolchain install
   leanprover/lean4:v4.36.0`.
2. Downloads `aeneas-<platform>.tar.gz` (158 MB) from the Aeneas release and checks its sha256.
   It unpacks the tarball to `$LP_TOOLCHAIN_DIR/nightly-2026.12.02-c5d8af8/` (default
   `LP_TOOLCHAIN_DIR=~/.cache/lean-proof-toolchain`), which then holds `aeneas`, `charon`,
   `charon-driver`, `rust-toolchain` and `backends/`. Last, it checks that `charon version`
   reports `CHARON_REV`.
3. Runs `rustup toolchain install nightly-2026-11-25 --profile minimal --component
   rustc-dev,llvm-tools,rust-src,miri`, because `charon-driver` links against that nightly's
   `librustc_driver`.
4. Runs a smoke test that pushes a one-function crate through `charon cargo --preset=aeneas` and
   `aeneas -backend lean`. On this first run, charon builds a full-MIR std sysroot with `cargo
   miri setup` into `$CHARON_CACHE_DIR/miri-sysroot/nightly-2026-11-25` (about 20 s, 93 MB).
   `env.sh` sets `CHARON_CACHE_DIR=$LP_TOOLCHAIN_DIR/charon-cache`.
5. When `GITHUB_PATH` is set, appends `~/.elan/bin` and the Aeneas directory to `GITHUB_PATH` and
   `CHARON_CACHE_DIR=…` to `GITHUB_ENV`. Later workflow steps then need no `source`.

Requirements:
- bash, curl, tar, `sha256sum` or `shasum`
- git (Lake clones dependencies)
- a C compiler/linker (`cc`, for cargo build scripts)
- rustup
- glibc ≥ 2.34 for `charon`/`charon-driver` (Ubuntu 22.04+); `aeneas` is static.

Release assets exist for linux-x86_64 (verified), linux-aarch64 and macos-aarch64 (both
unverified). On a machine without a default Rust toolchain, rustup makes the nightly the
default.

## Project layout

```
verification/
  core/                 pure Rust crate: the only code Charon/Aeneas see
    Cargo.toml          no dependencies; empty [workspace] table (standalone)
    src/lib.rs
  bindings/             napi-rs glue crate; depends on ../core, converts JS values, no logic
    Cargo.toml  build.rs  src/lib.rs  package.json  test.mjs
  lean/                 Lake project
    lakefile.toml  lean-toolchain  lake-manifest.json (commit it)  .gitignore
    Generated/          aeneas output, never edited by hand (DemoCore.lean)
    Spec/<Section>/<Unit>/   Lean-native models + statements `def X : Prop`, no proofs
    Bridge/<Section>/        proofs: @[step] specs and `theorem x : Spec.X` (lean-spec.md)
  PROOFS.md             what is proven, by section (`lp spec index`; commit it)
```

Name the core crate after the project (`demo_core`), never `core`. Aeneas uses the crate name as
the Lean namespace, and `core.*` is where Aeneas models the Rust standard library.

`Spec/` and `Bridge/` contain one folder per section and unit. For example,
`Spec/Billing/Fees/Defs.lean` is module `Spec.Billing.Fees.Defs`, and the `globs = ["Spec.+"]`
entries below pick up every level (verified).

## Rust → LLBC → Lean

```bash
cd verification/core
charon cargo --preset=aeneas --dest-file ../lean/demo_core.llbc   # 0.15 s for the demo crate
cd ../lean
aeneas -backend lean -loops-to-rec -dest Generated demo_core.llbc  # 1.4 s → Generated/DemoCore.lean
```

- `--preset=aeneas` is mandatory, per the Aeneas README.
- The output file is named after the `.llbc` file: `demo_core.llbc` gives `DemoCore.lean`, which
  is module `Generated.DemoCore`. The namespace comes from the crate name (`namespace demo_core`).
  Name the `.llbc` after the crate so that the module name stays stable.
- `-loops-to-rec` turns each loop into a recursive `*_loop` function (`partial_fixpoint`). Aeneas's
  own docs recommend this style for proofs. Without the flag, loops use the `loop` combinator plus
  a `*_loop.body` returning `ControlFlow`; see `aeneas-proving.md`.
- The generated file uses the Lean module system (`module`, `public import Aeneas`,
  `@[expose] public section`). Plain non-module files in `Spec/` and `Bridge/` import it fine.
- Output is deterministic. A second charon run gave a byte-identical `.llbc`, and the Ubuntu
  container generated a `DemoCore.lean` identical to the Arch one. CI can therefore regenerate and
  run `git diff --exit-code -- Generated`.
- `aeneas -no-progress-bar` keeps CI logs clean.
- **Split files.** For larger crates, or crates that use std items without a model, run `aeneas
  -backend lean -loops-to-rec -split-files -dest . -subdir Generated/DemoCore demo_core.llbc`.
  This writes `Generated/DemoCore/Types.lean` and `Funs.lean`, with imports like `public import
  Generated.DemoCore.Types` that match the Lake layout; this was verified to build. When std items
  lack a model, Aeneas also writes `TypesExternal_Template.lean` and
  `FunsExternal_Template.lean`, and `Funs.lean` then imports `…FunsExternal`. Copy the template to
  `FunsExternal.lean` and replace the `axiom`s with models. That is the one hand-written file
  inside `Generated/`. Template generation was verified; writing the models was not exercised.
- `charon cargo --help` and `aeneas -help` list the other flags, such as `--start-from`,
  `--exclude`, `--opaque` and `-namespace`.

## Lake project

`verification/lean/lean-toolchain`:

```
leanprover/lean4:v4.36.0
```

`verification/lean/lakefile.toml`:

```toml
name = "verification"
defaultTargets = ["Generated", "Spec", "Bridge"]

# Aeneas Lean library at the pinned Aeneas commit (brings Mathlib v4.36.0 with it).
[[require]]
name = "aeneas"
git = { url = "https://github.com/AeneasVerif/aeneas", subDir = "backends/lean" }
rev = "c5d8af800186a98386e77be1528830d6c98de5f0"

# Generated/: aeneas output, never edited by hand.
[[lean_lib]]
name = "Generated"
globs = ["Generated.+"]

# Spec/: Lean-native specs and the statements (def ... : Prop) about generated code.
[[lean_lib]]
name = "Spec"
globs = ["Spec.+"]

# Bridge/: proofs that the generated code meets the Spec statements.
[[lean_lib]]
name = "Bridge"
globs = ["Bridge.+"]
```

`verification/lean/.gitignore`: `/.lake` and `*.llbc`.

```bash
cd verification/lean
lake update          # once, when creating the project or bumping pins: clones deps, writes
                     # lake-manifest.json, Mathlib's post-update hook downloads its cache (1m45s)
lake exe cache get   # on every fresh checkout / CI run, before any `lake build`
lake build           # Generated + Spec + Bridge
lake build Bridge    # just one library (and what it imports)
lake env lean Scratch.lean   # check one file against the project's dependencies
```

- **Mathlib cache.** `lake exe cache get` downloads the Mathlib `.olean` files (9117 files)
  into `~/.cache/mathlib` (458 MB) and unpacks them into `.lake/packages/mathlib` (6.8 GB).
  Running `lake build` on a fresh checkout before `cache get` would compile Mathlib from source.
- **Aeneas comes prebuilt.** Aeneas's lakefile sets `preferReleaseBuild := true`, so the first
  `lake build` downloads `lean-build-aeneas-x86_64-unknown-linux-gnu.tar.gz` (68 MB) from the
  release tagged at the pinned commit. Lake then compiles only your own files, as long as the
  `CI` environment variable is unset (see the CI section).
- **Manifest.** `lake update` pins Mathlib and its dependencies to Aeneas's own manifest (they
  show `"inherited": true`). Do not run `lake update` in CI; use the committed manifest.

### `#eval`

The executable models in `Spec/` evaluate inside the project. Their `#eval` output shows up as
`info:` lines in `lake build`:

```lean
def countBelow (l : List Nat) (t : Nat) : Nat := (l.filter (· < t)).length
#eval countBelow [1, 5, 3, 9] 4  -- 2
```

The generated code is executable too, which is handy for differential tests against the model.
Run this in a scratch file with `lake env lean Scratch.lean`:

```lean
import Bridge.Pricing
open Aeneas Aeneas.Std Result
#eval (·.val) <$> demo_core.fee_cents 100000#u64 250#u64      -- Aeneas.Std.Result.ok 2500
#eval demo_core.fee_cents 0xFFFFFFFFFFFFFFFF#u64 2#u64        -- ...Result.fail ...Error.integerOverflow
#print axioms Bridge.count_below_correct  -- [propext, Classical.choice, Quot.sound]
```

`#print axioms` is the final check, and `lp spec axioms` runs it for every Bridge theorem: it fails
on anything beyond `propext`, `Classical.choice`, `Quot.sound`. A proof that depends on `sorryAx`,
on the `axiom`s that Aeneas emits for std items without a model, or on `native_decide` (Lean
v4.36 adds an auxiliary axiom for each use) is not a proof.

## Host bindings (napi-rs, Node 25)

`verification/bindings/Cargo.toml`:

```toml
[package]
name = "demo_bindings"
version = "0.1.0"
edition = "2021"

# Glue only: converts JS values and calls the verified core. No business logic here.
[lib]
crate-type = ["cdylib"]

[dependencies]
demo_core = { path = "../core" }
napi = "3"
napi-derive = "3"

[build-dependencies]
napi-build = "2"

# Aeneas models integer overflow as failure (a panic); release builds wrap silently unless
# overflow checks stay on. This profile also applies to demo_core when built from here.
[profile.release]
overflow-checks = true

[workspace]
```

`build.rs`: `fn main() { napi_build::setup(); }`

`src/lib.rs`:

```rust
use napi::bindgen_prelude::{Error, Result};
use napi_derive::napi;

/// A JS number as an integer in `lo..=hi`, or an error. The proofs cover only the valid inputs
/// (`signature.md`, `validInput`): NaN, a fraction or a value out of range must fail here,
/// instead of napi's conversion truncating it and the core running on it unproven.
fn int_in(name: &str, x: f64, lo: i64, hi: i64) -> Result<i64> {
    if x.is_finite() && x.fract() == 0.0 && x >= lo as f64 && x <= hi as f64 {
        Ok(x as i64)
    } else {
        Err(Error::from_reason(format!("{name} = {x} is outside the verified inputs (an integer in {lo}..={hi})")))
    }
}

/// Number of elements of `xs` strictly below `threshold` (verified: demo_core::count_below).
#[napi]
pub fn count_below(xs: Vec<f64>, threshold: f64) -> Result<u32> {
    let xs = xs.iter().map(|&x| int_in("xs[i]", x, 0, u32::MAX as i64).map(|v| v as u32))
        .collect::<Result<Vec<u32>>>()?;
    let threshold = int_in("threshold", threshold, 0, u32::MAX as i64)? as u32;
    // A JS array has fewer than 2^32 elements, so the count fits in u32.
    Ok(demo_core::count_below(&xs, threshold) as u32)
}

/// Fee in cents (verified: demo_core::fee_cents, for amount * rate <= u64::MAX).
/// `catch_unwind` turns a Rust panic into a JS exception instead of aborting the process.
#[napi(catch_unwind)]
pub fn fee_cents(amount_cents: f64, rate_bps: f64) -> Result<i64> {
    let amount = int_in("amountCents", amount_cents, 0, 1 << 53)? as u64;
    let rate = int_in("rateBps", rate_bps, 0, 1 << 53)? as u64;
    if amount.checked_mul(rate).is_none() {  // the rest of validInput: amount * rate fits in u64
        return Err(Error::from_reason("amountCents * rateBps overflows: outside the verified inputs"));
    }
    i64::try_from(demo_core::fee_cents(amount, rate)).map_err(|_| Error::from_reason("fee too large"))
}
```

`package.json`:

```json
{
  "name": "demo-bindings",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "main": "index.js",
  "types": "index.d.ts",
  "scripts": {
    "build": "napi build --platform --release --esm --js index.js",
    "test": "node test.mjs"
  },
  "napi": { "binaryName": "demo-bindings" },
  "devDependencies": { "@napi-rs/cli": "3.11.1" }
}
```

`test.mjs`:

```js
import assert from 'node:assert/strict';
import { countBelow, feeCents } from './index.js';

assert.equal(countBelow([1, 5, 3, 9], 4), 2);
assert.equal(feeCents(100_000, 250), 2_500);
// Outside the verified inputs: a JS error, never a truncated, wrapped or guessed number.
assert.throws(() => feeCents(2 ** 53, 1_000_000));  // amount * rate overflows u64
assert.throws(() => feeCents(1000.5, 250));          // napi alone would read 1000
assert.throws(() => countBelow([1, NaN], 4));        // napi alone would read NaN as 0
assert.throws(() => countBelow([1, 2], -1));
```

```bash
cd verification/bindings
npm install          # 15 s
npm run build        # 28 s cold → index.js (ESM loader), index.d.ts, demo-bindings.linux-x64-gnu.node
node test.mjs        # also works from TypeScript: Node 25 runs `node test.ts` directly
```

- **Overflow checks.** Release builds wrap on overflow unless `overflow-checks = true`. Measured
  with an earlier version of this binding that did not check the precondition: without the
  setting, `feeCents(2**53, 1e6)` returned `518814677073081`; with it, it threw `attempt to
  multiply with overflow`. Only the checked build matches the semantics Aeneas proved: overflow
  means failure, never a wrong number. The binding's own check now rejects that input first;
  overflow checks stay as the second line of defence.
- **Panics.** `#[napi(catch_unwind)]` turns a panic into a JS exception. Without it, a panic
  cannot cross the FFI boundary.
- **Inputs: `f64` plus a check, never napi's integer types.** napi's own `u32`/`i64`
  conversions never fail: they truncate a fraction and read NaN as 0. Measured on a binding with
  `i64` parameters: a NaN price gave a fee of 0, a price of 4000.7 was charged as 4000, and a
  price above the proven range returned a number, all without an error. So every number comes in
  as `f64` (`Vec<f64>` for arrays) and becomes the core's integer type only through `int_in`,
  with the ranges of `signature.md` (exactly `validInput`); a relational precondition (here
  `amount * rate` fits in u64) is checked the same way. Results go back as `i64`/`u32`. The generated `index.d.ts` gives the TS host its
  types.
- **The verified unit is the core.** Charon is never run on `bindings/`.

## Timings and disk use (dev box: 8 cores, fast network)

| Step | Time |
|---|---|
| `install.sh`, cold: elan + Lean (607 MB download) | ~75 s |
| `install.sh`, cold: Aeneas tarball (download + sha256 + unpack) | ~5 s |
| `install.sh`, cold: Rust nightly + components | ~33 s |
| `install.sh`, cold: smoke test incl. miri sysroot | ~21 s |
| `install.sh`, re-run | 0.8 s |
| `charon cargo --preset=aeneas` (demo crate) | 0.15 s |
| `aeneas -backend lean -loops-to-rec` | 1.4 s |
| `lake update` (new project, includes Mathlib cache download) | 1m45s |
| `lake exe cache get`, fresh checkout, `~/.cache/mathlib` warm | 1m39s (git fetch deps, build the `cache` exe, unpack) |
| `lake exe cache get`, `.lake` already populated | 7 s |
| first `lake build` (Aeneas archive + 5 project files) | 14–25 s |
| same, but with `CI=true` (Aeneas compiled from source) | 285 s |
| `lake build` after editing Bridge | 5 s |
| `npm install` + `npm run build` (bindings, cold) | 15 s + 28 s |

| Location | Size |
|---|---|
| `~/.elan` (Lean v4.36.0) | 3.1 GB |
| `~/.rustup/toolchains/nightly-2026-11-25-*` | 1.5 GB |
| `$LP_TOOLCHAIN_DIR/nightly-2026.12.02-c5d8af8` | 559 MB |
| `$LP_TOOLCHAIN_DIR/charon-cache` (miri sysroot) | 93 MB |
| `verification/lean/.lake` | 7.4 GB (Mathlib 6.8 GB, Aeneas 493 MB) |
| `~/.cache/mathlib` | 458 MB |
| `bindings/target` + `node_modules` | 173 MB + 86 MB |

Total is about 13 GB. Keep `LP_TOOLCHAIN_DIR` and Lake projects off a tmpfs `/tmp`.

## CI (GitHub Actions)

Steps, as run in the Ubuntu container:

```bash
bash verification/toolchain/install.sh                 # writes GITHUB_PATH / GITHUB_ENV (after lp ci install)
cd verification/core && charon cargo --preset=aeneas --dest-file ../lean/demo_core.llbc
cd ../lean && aeneas -backend lean -loops-to-rec -no-progress-bar -dest Generated demo_core.llbc
git diff --exit-code -- Generated                      # committed Lean must match the Rust source
env -u CI lake exe cache get && env -u CI lake build   # `env -u CI`: see below
```

**Run Lake with `CI` unset.** GitHub Actions always sets `CI=true`. Aeneas's lakefile reads it
when it is configured: `precompileModules := notCI` for `AeneasMeta`. The prebuilt release
archive only matches the configuration with `CI` unset. With `CI=true`, Lake treats `Aeneas.*`
and `AeneasMeta.*` as out of date and compiles all of Aeneas from source. In the first container
run that cost 285 s (8 cores) instead of about 25 s. With `env -u CI`, the second run built 0
Aeneas modules.

Lake caches the evaluated configuration in `.lake`, so the value from the first Lake command
sticks. Run every Lake command as `env -u CI lake …`. If a `.lake` was already configured with
`CI` set, run `env -u CI lake -R build` once to reconfigure.

Caching advice. The save/restore was simulated in the container with `tar` over exactly these
paths, with `CI=true` and a fresh rustup before the restore. The YAML itself has not been run on
GitHub. Cache the toolchain on `versions.env` and the Lake packages on the manifest:

```yaml
- uses: actions/cache@v4
  with:
    path: |
      ~/.elan
      ~/.cache/lean-proof-toolchain
      ~/.rustup/toolchains/nightly-2026-11-25-x86_64-unknown-linux-gnu
      ~/.rustup/update-hashes/nightly-2026-11-25-x86_64-unknown-linux-gnu
    key: proof-toolchain-${{ runner.os }}-${{ hashFiles('verification/toolchain/versions.env') }}
- run: bash verification/toolchain/install.sh
- uses: actions/cache@v4
  with:
    path: |
      ~/.cache/mathlib
      verification/lean/.lake
    key: lake-${{ runner.os }}-${{ hashFiles('verification/lean/lean-toolchain', 'verification/lean/lake-manifest.json') }}
```

Measured in the container:

| | Cold (no cache) | After cache restore |
|---|---|---|
| `install.sh` | 147 s | 1 s (rustup reports the nightly "unchanged") |
| `env -u CI lake exe cache get` | 126 s | 14 s |
| `env -u CI lake build` | 25 s | 1 s |
| Cache size, toolchain paths | | 5.1 GB as tar, 1.47 GB zstd |
| Cache size, `~/.cache/mathlib` + `.lake` | | 8.0 GB as tar, 2.67 GB zstd |

- Together the two caches use about 4.1 GB of GitHub's 10 GB per-repository cache. If space is
  tight, cache only `~/.cache/mathlib` (458 MB). `lake exe cache get` then skips the download but
  still takes about 1m40s, because cloning the dependencies and unpacking 6.8 GB of `.olean`
  files dominate.
- Cache `~/.rustup/update-hashes/<toolchain>` together with the toolchain directory. With both
  restored, rustup reports the nightly as "unchanged".
- Do not let `lake update` run in CI. The `lean-toolchain` hash is in the `.lake` cache key, so
  a toolchain bump never restores an old `.lake`.

## Troubleshooting

- **`lake build` starts compiling `Mathlib.*`.** `lake exe cache get` was skipped, or the
  Mathlib rev in `lake-manifest.json` is not the one Aeneas pins. Stop the build, run `lake exe
  cache get`, then build again.
- **`lake build` compiles `Aeneas.*` / `AeneasMeta.*` modules.** The Aeneas lakefile was
  configured with the `CI` environment variable set, so the prebuilt archive no longer matches.
  Run `env -u CI lake -R build`. `lake build --no-build` reports "target is out-of-date" without
  building anything.
- **Cargo complains about a parent workspace.** Keep the empty `[workspace]` table in
  `core/Cargo.toml` and `bindings/Cargo.toml`.
- **The generated module name changed.** It follows the `.llbc` file name; see above.
- **The `.node` addon returns wrong numbers on overflow.** `overflow-checks = true` is missing
  from the bindings crate's `[profile.release]`.
- **charon tries to install a Rust toolchain.** Charon runs `charon-driver` through `rustup run
  nightly-2026-11-25`. If that toolchain is missing, it installs it itself with rustup's default
  (larger) profile. Run `install.sh` first. (This comes from reading `toolchain.rs` in Charon,
  not from a run.)
- **No space left.** `/tmp` here is a 7.8 GB tmpfs, and Mathlib alone unpacks to 6.8 GB. Point
  `LP_TOOLCHAIN_DIR` and the project at a real disk.
- **Generated code shows `sorry` or `axiom`.** A Rust feature has no translation, or a std item
  has no model; see the limits in `aeneas-proving.md`. The generated file still compiles, but
  proofs about those functions are meaningless.
