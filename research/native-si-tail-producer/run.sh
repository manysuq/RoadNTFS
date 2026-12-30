#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
[ "$#" -eq 2 ] || { printf 'Usage: %s /path/LogFile.py /path/fslog.c\n' "$0" >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
if [ -n "${RUST_SYSROOT:-}" ]; then
    "${RUSTC:-rustc}" --sysroot "$RUST_SYSROOT" --edition=2021 -O "$here/producer.rs" -o "$tmp/producer"
else
    "${RUSTC:-rustc}" --edition=2021 -O "$here/producer.rs" -o "$tmp/producer"
fi
python3 -B "$here/verify.py" --producer "$tmp/producer" --dfir "$1" --linux "$2" > "$tmp/results.json"
cmp "$here/results.json" "$tmp/results.json"
printf '%s\n' 'Independent native SI tail producer proof matched all deterministic results.'
