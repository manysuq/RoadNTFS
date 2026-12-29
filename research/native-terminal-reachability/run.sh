#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
test "$#" = 4
r=research/native-terminal-reachability
o=$(mktemp -d)
trap 'rm -rf "$o"' EXIT HUP INT TERM
rustc=${RUSTC:-rustc}
compile() {
    if [ -n "${RUST_SYSROOT:-}" ]; then
        "$rustc" --sysroot "$RUST_SYSROOT" --edition=2021 -D warnings -O "$@"
    else
        "$rustc" --edition=2021 -D warnings -O "$@"
    fi
}
"$rustc" --version
compile --crate-name native_lfs_wire --crate-type rlib research/native-lfs-wire/lib.rs -o "$o/libnative_lfs_wire.rlib"
compile "$r/roundtrip.rs" --extern native_lfs_wire="$o/libnative_lfs_wire.rlib" -L dependency="$o" -o "$o/roundtrip"
python3 -B "$r/audit.py" --archive "$1" --dfir "$2" --linux "$3" --threeg "$4" --roundtrip "$o/roundtrip" > "$o/results.json"
cmp "$r/results.json" "$o/results.json"
echo 'Pinned terminal and reachability audit: exact saved report matches.'
