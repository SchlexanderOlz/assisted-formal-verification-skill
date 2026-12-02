#!/usr/bin/env bash
# Install the pinned proof toolchain (see versions.env). No sudo; safe to re-run.
#   elan + Lean           -> $ELAN_HOME (default ~/.elan)
#   aeneas, charon        -> $LP_TOOLCHAIN_DIR/$AENEAS_RELEASE (default ~/.cache/lean-proof-toolchain)
#   charon's Rust nightly -> rustup toolchain $CHARON_RUST_TOOLCHAIN
# Afterwards:  . toolchain/env.sh
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$here/env.sh"
log() { printf '\n==> %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  platform=linux-x86_64 ;;
  Linux-aarch64) platform=linux-aarch64 ;;
  Darwin-arm64)  platform=macos-aarch64 ;;
  *) die "no Aeneas release for $(uname -sm)" ;;
esac
command -v rustup >/dev/null || die "rustup is required (https://rustup.rs)"

# 1. elan and the pinned Lean toolchain.
if [ ! -x "$ELAN_HOME/bin/elan" ]; then
  log "Installing elan into $ELAN_HOME"
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --no-modify-path --default-toolchain none
fi
log "Installing $LEAN_TOOLCHAIN"
elan toolchain install "$LEAN_TOOLCHAIN"   # no-op if already installed

# 2. Aeneas release: aeneas plus charon/charon-driver built at the charon-pin.
if [ ! -x "$AENEAS_DIR/aeneas" ]; then
  asset="aeneas-$platform.tar.gz"
  want_var="AENEAS_SHA256_${platform//-/_}"
  mkdir -p "$LP_TOOLCHAIN_DIR"
  tmp="$(mktemp -d "$LP_TOOLCHAIN_DIR/.download.XXXXXX")"
  trap 'rm -rf "$tmp"' EXIT
  log "Downloading Aeneas $AENEAS_RELEASE ($asset)"
  curl -sSfL --retry 3 -o "$tmp/$asset" \
    "https://github.com/AeneasVerif/aeneas/releases/download/$AENEAS_RELEASE/$asset"
  [ "$(sha256 "$tmp/$asset")" = "${!want_var}" ] || die "sha256 mismatch for $asset"
  mkdir "$tmp/x" && tar -xzf "$tmp/$asset" -C "$tmp/x"
  rm -rf "$AENEAS_DIR" && mv "$tmp/x" "$AENEAS_DIR"
fi
grep -q "\"$CHARON_RUST_TOOLCHAIN\"" "$AENEAS_DIR/rust-toolchain" \
  || die "CHARON_RUST_TOOLCHAIN in versions.env does not match $AENEAS_DIR/rust-toolchain"
[[ "$(charon version)" == *"$CHARON_REV"* ]] || die "bundled charon is not at CHARON_REV"

# 3. The Rust nightly charon-driver links against; miri + rust-src build charon's std sysroot.
log "Installing Rust $CHARON_RUST_TOOLCHAIN for charon"
rustup toolchain install "$CHARON_RUST_TOOLCHAIN" --profile minimal --component "$CHARON_RUST_COMPONENTS"

# 4. Smoke test: Rust -> LLBC -> Lean on a one-function crate.
#    The first run also builds charon's full-MIR std sysroot into $CHARON_CACHE_DIR (~20 s).
smoke="$LP_TOOLCHAIN_DIR/smoke/$AENEAS_RELEASE"
if [ ! -f "$smoke/ok" ]; then
  log "Smoke test: charon + aeneas"
  rm -rf "$smoke" && mkdir -p "$smoke/src"
  printf '[package]\nname = "smoke"\nversion = "0.0.0"\nedition = "2021"\n\n[workspace]\n' > "$smoke/Cargo.toml"
  echo 'pub fn add(a: u32, b: u32) -> u32 { a + b }' > "$smoke/src/lib.rs"
  (cd "$smoke" && charon cargo --preset=aeneas && aeneas -backend lean -dest lean smoke.llbc)
  grep -rq 'def add' "$smoke/lean" || die "aeneas produced no Lean definition for the smoke crate"
  touch "$smoke/ok"
fi

# 5. GitHub Actions: expose the tools to later steps of the job.
if [ -n "${GITHUB_PATH:-}" ]; then
  printf '%s\n' "$ELAN_HOME/bin" "$AENEAS_DIR" >> "$GITHUB_PATH"
  echo "CHARON_CACHE_DIR=$CHARON_CACHE_DIR" >> "$GITHUB_ENV"
fi

log "Toolchain ready"
echo "aeneas: $(aeneas -version)"
echo "charon: $(charon version)"
echo "lean:   $(elan run "$LEAN_TOOLCHAIN" lean --version)"
echo "rustc:  $(rustup run "$CHARON_RUST_TOOLCHAIN" rustc --version)"
