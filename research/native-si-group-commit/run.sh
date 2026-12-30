#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
[ "$#" -eq 0 ] || exit 2
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
python3 -B "$here/budget.py" > "$tmp/budget.json"
python3 -B "$here/verify.py" > "$tmp/results.json"
cmp "$here/budget.json" "$tmp/budget.json"
cmp "$here/results.json" "$tmp/results.json"
printf '%s\n' 'Independent abstract group-commit readiness, capacity, receipt and recovery proof matched deterministic results.'
