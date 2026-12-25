# Atomic nonresident unlink in existing allocated I30 leaf (kind 43)

Experimental journal-only; read-only default. Closed ordinary singly-linked
regular file, ASCII name, 1–2 initialized uncompressed nonsparse nonresident
4 KiB clusters, 1 KiB FILE records, existing allocated I30 **leaf** with more
than one key, one physical volume allocation bitmap block. The ordinary
resident I30 parent unlink remains kind 35. A preflight EOPNOTSUPP on that
path may try this separate route proof, but never after a transaction attempt
or corruption/IO error. No separator deletion, leaf balancing, open unlink,
complex attribute or multi-bitmap geometry. No separate partial truncate.

The strict full-tree traversal checks the index bitmap, child VCNs, physical
leaf location, unique source reference, exact duplicate FILE_NAME bytes,
sorted order and leaf semantics. A full initialized-MFT audit compares active
records with the old MFT bitmap and proves exclusive ownership of all touched
physical blocks including exact parent $I30 INDEX_ALLOCATION, target MFT,
MFT allocation bitmap, native volume bitmap, and the original ordinary unnamed
DATA mapping. Other active stream aliases, false bits, malformed log images,
and changed immutable data witnesses are rejected. Recovery also invokes the
combined journal-wide metadata ownership proof before any replay write.

The source parser additionally accepts only the stock ntfs3 canonical
**resident**, unnamed, unflagged Linux POSIX EA pair: EA_INFORMATION length 8
with packed 45, NEED_EA=0, query size60; EA value 60 bytes containing three
exact 20-byte entries, zero flags/NUL/padding, unique `$LXUID`, `$LXGID`,
`$LXMOD` four-byte values and ordinary regular-file mode. No other EA names,
nonresident or unknown attached attributes accepted. This permits actual
native-created files with their ordinary resident metadata, without changing
the strict ordinary allocation/resize parser. `namespace::posix_ea` exposes
one validator for the same exact regular/directory tuple; it never mutates
EA bytes. Closed deletion retires the entire FILE; inactive resident bytes,
including the tuple, remain exact and no other physical allocations exist.

Plan `[dirty, allocated leaf INDX, target FILE, MFT bitmap, volume bitmap,
N immutable data witnesses]` = 6–7 blocks. Forward durability: PREPARED,
dirty, remove name, retire exact FILE/sequence, clear MFT bit, clear data bits,
COMMITTED, dirty clear, CLEAN, with separate barriers between dependent
phases. Undo reserves volume bits, restores MFT bit, target then leaf, then
clean. Physical witness old/new/live bytes must match exactly, never written.
Raw target/leaf/bitmap mutations are independently reconstructed from logged
old data, including torn-sector states. Recovery reuses the temporary new
payload area as tree traversal workspace before loading logged new bytes,
so maximum old/new payload workspace 56 KiB, under existing 64 KiB cap.
After commit read back retired FILE before clearing cached run mapping.

## Verification

95/95 runnable combined Rust model/unit tests passed, two prior ignored;
includes serial/batched before/after/torn write/barrier cuts, repeated undo,
immutable witness rejection and exact native POSIX EA tuple unit cases.
Actual stock NTFS3 created two nonresident files in allocated leaf VCN1,
4096 and 4105 bytes (LCNs 8708 and 8709/8710). Both deleted successfully
with open FD refusal preserving original bytes, all other 79 names and sibling
mapped file data unchanged, exact native statfs released cluster count,
Rust reopen and stock read-only remount, independent `ntfscat`, `ntfsfix -n`
and raw exact INDX removal / FILE retirement / both bitmaps and unchanged
physical data. The untouched parent FILE remained identical.

11 actual live write failures (all critical two-cluster stages and one-cluster
commit boundaries), one interrupted rollback, exact whole-volume rollback or
finalization outside reserved journal bytes. 20 malformed/refusal cases:
CRC-valid dishonest new INDX/bitmaps/witness, live changed data witness,
pending and preflight exclusive physical owner aliases, false native bitmap
bits, canonical EA NEED_EA/name/mode failures. All complete SHA unchanged.
Separate actual mixed old/new sectors across all five mutable blocks recovered
exact; valid nonresident internal separator and valid 256 MiB native relocated
file with 2 differently mapped volume bitmap blocks (LCNs33100,292) refused
with unchanged full image and name/data. The latter must mount and refuse the
actual operation; no mount refusal substituted. Native check is not Windows
certification; the private journal is not native `$LogFile`. Tests use only
private regular disposable guest image files, no host devices/mounts/modules.

Run `RNTFS_CPUSET=8-9 python3 scripts/index-nr-unlink-test.py` with suitable
local CPU affinity; `--boundaries-only`, `--wide-only` for focused checks.
`results/index-nr-unlink-checks.txt` and `results/index-nr-model-tests.txt`.
