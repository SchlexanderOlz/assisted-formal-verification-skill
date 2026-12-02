# Source this file to put the pinned proof toolchain on PATH:   . toolchain/env.sh
# Gives: lean, lake, elan, aeneas, charon (run toolchain/install.sh once first).
_lp_here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
. "$_lp_here/versions.env"
unset _lp_here

export LP_TOOLCHAIN_DIR="${LP_TOOLCHAIN_DIR:-$HOME/.cache/lean-proof-toolchain}"
export ELAN_HOME="${ELAN_HOME:-$HOME/.elan}"
# Charon builds a full-MIR std sysroot (cargo miri setup) on first use and caches it here.
export CHARON_CACHE_DIR="${CHARON_CACHE_DIR:-$LP_TOOLCHAIN_DIR/charon-cache}"
export AENEAS_DIR="$LP_TOOLCHAIN_DIR/$AENEAS_RELEASE"

case ":$PATH:" in *":$AENEAS_DIR:"*) ;; *) PATH="$AENEAS_DIR:$PATH" ;; esac
case ":$PATH:" in *":$ELAN_HOME/bin:"*) ;; *) PATH="$ELAN_HOME/bin:$PATH" ;; esac
export PATH
