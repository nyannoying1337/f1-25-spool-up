#!/usr/bin/env bash
# Linux counterpart of build.cmd: runs the host tests under wine, then builds native/grid_start_2026.dll.
#   native/build.sh            tests and DLL
#   native/build.sh --tests    tests only
# Needs zig 0.17 (set ZIG if it is not on PATH) and wine. The tests get a wine prefix of their own. With GAME_EXE set to
# an F1_25.exe, or the game in Steam's default folder, flow_test also compares the build checks with the real exe.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
ZIG=${ZIG:-zig}
command -v "$ZIG" >/dev/null || { echo "build: zig not found; put it on PATH or set ZIG" >&2; exit 1; }
command -v wine >/dev/null || { echo "build: wine not found; the tests are Windows programs" >&2; exit 1; }
export WINEPREFIX=${SPOOL_UP_WINEPREFIX:-${XDG_CACHE_HOME:-$HOME/.cache}/f1-25-addon-tests/wine} WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
export GAME_EXE=${GAME_EXE:-$HOME/.steam/steam/steamapps/common/F1 25/F1_25.exe}
mkdir -p build "$WINEPREFIX"
CXX=("$ZIG" c++ -target x86_64-windows-gnu -std=c++20 -fms-extensions -Wno-macro-redefined -DWIN32_LEAN_AND_MEAN -DNOMINMAX
     -DUNICODE -D_UNICODE -Iinclude)
"${CXX[@]}" -O2 -o build/model_test.exe test/model_test.cpp
wine build/model_test.exe
"${CXX[@]}" -O1 -o build/flow_test.exe test/flow_test.cpp -luser32 -lkernel32
wine build/flow_test.exe
[ "${1:-}" = --tests ] && exit 0
# The export table names the output file, so the DLL is always written as grid_start_2026.dll.
"${CXX[@]}" -O2 -DNDEBUG -shared -s -o build/grid_start_2026.dll src/grid_start.cpp -luser32 -lkernel32
cp build/grid_start_2026.dll grid_start_2026.dll
echo "built $PWD/grid_start_2026.dll"
