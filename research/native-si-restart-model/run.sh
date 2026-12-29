#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# From repository root. No disk images, mounts, device operations, or network.
set -eu
r=research/native-si-restart-model
test -f "$r/lib.rs"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT HUP INT TERM
rustc=${RUSTC:-rustc}
compile() {
    if [ -n "${RUST_SYSROOT:-}" ]; then
        "$rustc" --sysroot "$RUST_SYSROOT" --edition=2021 -D warnings -O "$@"
    else
        "$rustc" --edition=2021 -D warnings -O "$@"
    fi
}
"$rustc" --version
compile --crate-name native_lfs_wire --crate-type rlib research/native-lfs-wire/lib.rs -o "$out/libnative_lfs_wire.rlib"
compile --crate-name native_lfs_placement --crate-type rlib research/native-lfs-placement/lib.rs --extern native_lfs_wire="$out/libnative_lfs_wire.rlib" -L dependency="$out" -o "$out/libnative_lfs_placement.rlib"
compile --crate-name native_si_restart_model --crate-type rlib "$r/lib.rs" --extern native_lfs_wire="$out/libnative_lfs_wire.rlib" --extern native_lfs_placement="$out/libnative_lfs_placement.rlib" -L dependency="$out" -o "$out/libnative_si_restart_model.rlib"
compile --test "$r/tests.rs" --extern native_si_restart_model="$out/libnative_si_restart_model.rlib" --extern native_lfs_wire="$out/libnative_lfs_wire.rlib" -L dependency="$out" -o "$out/tests"
compile "$r/trace.rs" --extern native_si_restart_model="$out/libnative_si_restart_model.rlib" -L dependency="$out" -o "$out/trace"
"$out/tests"
python3 -B "$r/verify.py" --trace-bin "$out/trace" > "$out/results.json"
cmp "$r/results.json" "$out/results.json"
cat "$out/results.json"
