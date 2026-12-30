#!/bin/sh
set -eu
[ "$#" -eq 3 ] || { echo "usage: $0 NTFS_BIN NTFS_LIB NTFS_INCLUDE" >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
python3 -B "$here/audit.py" > "$tmp/audit.json"
cmp "$here/audit-results.json" "$tmp/audit.json"
python3 -B "$here/fixture.py" --tools "$1" --lib "$2" --include "$3" > "$tmp/fixture.json"
cmp "$here/fixture-results.json" "$tmp/fixture.json"
echo "Standard source audit, historical profiles and both native footprint fixtures verified"
