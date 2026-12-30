#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
[ "$#" -eq 2 ] || { printf 'Usage: %s /path/LogFile.py /path/fslog.c\n' "$0" >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
python3 -B "$here/verify.py" --dfir "$1" --linux "$2" > "$tmp/results.json"
cmp "$here/results.json" "$tmp/results.json"
printf '%s\n' 'Independent compact authority proof matched all deterministic results.'
