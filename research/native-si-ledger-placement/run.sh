#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
[ "$#" -eq 2 ] || { printf 'Usage: %s /path/to/ntfs-tools/usr/bin /path/to/ntfs-tools/usr/lib\n' "$0" >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
python3 -B "$here/verify.py" --tools "$1" --lib "$2" > "$tmp/results.json"
cmp "$here/results.json" "$tmp/results.json"
printf '%s\n' 'Independent NTFS allocated-ledger and abstract retirement proof matched deterministic results.'
