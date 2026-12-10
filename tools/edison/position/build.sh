#!/usr/bin/env bash
# Builds edison_position, the position loader, from the certified xmake packages. No xmake is run.
#
# tools/edison/forward_model/build.sh is pinned by hash (tools/edison/heldout/m3b-search-manifest.json and the files
# stage_b_search.py checks), so this repeats its package checks instead of adding a target there: the core package is found
# by its manifest, every configuration but the certified one is refused, and the library's sha256 must be the certified
# build's.
#
# Since core revision r7 (December 9, 2026: Edison's Damage Step sub-steps) this file names its own core: the forward
# model's build.sh stays pinned to r5 for the frozen search studies, and the position loader follows xmake.lua, the
# revision the certification runs on. The search binaries built by that file therefore play r5's rules.
#
# It writes build/forward_model/edison_position and nothing else: one translation unit, no object files, no core-pin.txt.
# Usage: build.sh [OUTPUT]   OUTPUT, if given, is the path written instead (with the same checks), so a second binary can be
#                            built beside one that a running job uses
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HERE="$ROOT/tools/edison/position"
FM="$ROOT/tools/edison/forward_model"
PKG="$HOME/.xmake/packages"
EXPECT_HARDENING=r7
EXPECT_CORE_SHA256=81641cc9f7db04e190888bbd777de598a80bfbacd4482eeea50c33ec8c8a4671

die() { echo "build.sh: REFUSED: $*" >&2; exit 1; }

grep -q "edison_early_trigger = true, edison_hardening = \"$EXPECT_HARDENING\"" "$ROOT/xmake.lua" \
  || die "xmake.lua no longer requires edison_hardening = \"$EXPECT_HARDENING\""

matches=()
for dir in "$PKG"/y/ygopro-core/0.0.2/*/; do
  m="$dir/manifest.txt"
  [ -f "$m" ] || continue
  grep -q 'edison_early_trigger = true' "$m" || continue
  grep -q "edison_hardening = \"$EXPECT_HARDENING\"" "$m" || continue
  grep -q 'debug = false' "$m" || continue
  grep -q 'shared = false' "$m" || continue
  grep -q 'mode = "release"' "$m" || continue
  matches+=("${dir%/}")
done
[ "${#matches[@]}" -eq 1 ] || die "need exactly one core package with early trigger and hardening $EXPECT_HARDENING, found ${#matches[@]}: ${matches[*]:-none}"
CORE="${matches[0]}"
got="$(sha256sum "$CORE/lib/libygopro-core.a" | cut -d' ' -f1)"
[ "$got" = "$EXPECT_CORE_SHA256" ] || die "core library $got is not the certified $EXPECT_CORE_SHA256"

LUA_HASH="$(sed -n '/lua = {/,/}/s/.*buildhash = "\([0-9a-f]*\)".*/\1/p' "$CORE/manifest.txt")"
LUA_VER="$(sed -n '/lua = {/,/}/s/.*version = "\([^"]*\)".*/\1/p' "$CORE/manifest.txt")"
LUA="$PKG/l/lua/$LUA_VER/$LUA_HASH"
[ -d "$LUA" ] || die "the core's Lua package $LUA is missing"

FMT="$PKG/f/fmt/10.2.1/661aacf15d164223b9da55feb5616065"
GLOG="$PKG/g/glog/v0.6.0/98bb9424878c424382eb29e8237853f9"
GFLAGS="$PKG/g/gflags/v2.3.1/8338b247002044cbaa6bcca58a29a392"
SQL="$PKG/s/sqlite3/3.43.0+200/95fcc1aa9fa6461d859b22bc16ee0811"
SQLCPP="$PKG/s/sqlitecpp/3.2.1/933cfe1510514674b6adfaba68903085"
UD="$PKG/u/unordered_dense/v4.4.0/658322d51189425c89b903e244f839f8"
CQ="$PKG/c/concurrentqueue/v1.0.4/40b39cfb949741cfbb04b0eff8ec6596"
OUT="$ROOT/build/forward_model"
TARGET="${1:-$OUT/edison_position}"
[ $# -le 1 ] || die "usage: build.sh [OUTPUT]"
mkdir -p "$(dirname "$TARGET")"

INCLUDES=(-I"$ROOT/ygoenv" -I"$FM" -I"$CORE/include" -I"$LUA/include" -I"$LUA/include/lua"
          -I"$FMT/include" -I"$GLOG/include" -I"$GFLAGS/include" -I"$SQL/include" -I"$SQLCPP/include"
          -I"$UD/include" -I"$CQ/include" -I"$CQ/include/concurrentqueue" -I"$ROOT/tools/edison/search")
LIBS=("$CORE/lib/libygopro-core.a" "$LUA/lib/liblua.a" "$SQLCPP/lib/libSQLiteCpp.a"
      "$SQL/lib/libsqlite3.a" "$GLOG/lib/libglog.a" "$FMT/lib/libfmt.a"
      -L"$GFLAGS/lib" -lgflags -lpthread -ldl -lm)
FLAGS=(-std=c++17 -O3 -march=native -g -w -DGLOG_NO_EXPORT= -DGLOG_EXPORT=
       -DFM_CORE_PIN="\"$EXPECT_HARDENING:$EXPECT_CORE_SHA256\"")

# Built under a temporary name and moved into place, so a failed build leaves no half-written binary.
g++ "${FLAGS[@]}" "${INCLUDES[@]}" "$HERE/edison_position.cpp" -o "$TARGET.tmp" "${LIBS[@]}"
mv "$TARGET.tmp" "$TARGET"
echo "built $TARGET (core $(basename "$CORE"), hardening $EXPECT_HARDENING)"
