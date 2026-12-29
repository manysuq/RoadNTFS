# Native LFS placement / conservative reservation (pure research)

Follow-up to #76. Deterministic arithmetic only, no LFS producer, no I/O, no replay, no kernel/default changes. A placement is not a storage commitment; caller-provided roots are not proof of durable publication or of completeness of outstanding references.


## What the library does

The dependency-free `no_std` arithmetic library uses the isolated #76
wire codec. It accepts a typed LFS v1.1 geometry (4 KiB log pages, 512-byte
USA stride, one client, bounded log size). Log RSTR pages 0/1 and tail
pages 2/3 are **excluded** from the circular record capacity. In the native
2 MiB fixture there are 508 circular pages.

- A record has a 48-byte header, followed by its client bytes, padded to
  the next 8-byte boundary. The first header fits entirely on its starting
  page; client data can continue from byte 64 of subsequent pages.
  Starting at offset 4048 can yield a genuine header-only first page
  followed by payload on the next page. It is not an unsupported special
  case: one such native record was recovered in the static trace.
- `layout` produces exact logical page epochs, source offsets, payload
  ranges, final padding, exclusive end position, and next LSN. Wrap
  skips pages 0–3 and increments the sequence. Sequence exhaustion and
  self-overlap are refused. A header may not straddle a page, and the
  unsupported record-size/geometry forms are rejected.
- Pack and Seal are explicit alternatives. Pack continues where a whole
  header fits; otherwise it skips unallocatable suffix bytes and moves
  to the next page. Seal advances after the same record regardless of
  unused suffix. This does not claim that a native runtime necessarily
  selects either policy in an arbitrary state.
- Tail observation exposes both actual dedicated slots. A partial logical
  final page emits a **future publication consideration**, never a chosen
  physical victim or a claim that one tail can be overwritten.

The observed layout is consistent with the separate
[Linux NTFS3 LFS reader](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c)
(`final_log_off`, `next_log_lsn`, `read_log_rec_buf`); source digest is
in results.json. The reader also looks at the final page's native header
to decide whether the next record begins on a new page. This is why
explicit sealing is represented instead of guessing its publication
policy from geometry. No Linux writer or recovery code is imported.

## Conservative retention and capacity

For circular page count P, physical page p ∈ [4, end), epoch s, use the
monotone ordinal E = s × P + p − 4, with checked sequence arithmetic.
Let O be the page ordinal of the minimum outstanding required LSN.
New spans may append only within [O, O+P). Thus their page epochs cannot
reuse the physical page containing that oldest required LSN or later
retained pages from a preceding ring incarnation. The entire oldest
required page is retained: we do not reuse its prefix. Existing bytes
on the current partial page **must be preserved by a future writer**.

The bounded `Retention` constructor:

1. Requires two distinct active NTFS RSTR/client checkpoint roots from
   the same client epoch/cluster profile. In this observed profile the
   current LSN equals the client restart LSN, flags and chkdsk LSN are
   zero, and its payload length is 112 B. States with current trailing
   action records or another tail geometry are refused rather than
   inferred. Their typed fields and LSN references must pass the codec
   checks.
2. Includes both roots' current, oldest, checkpoint start/restart and
   table dump references, plus an explicit list of all unresolved
   dependency LSNs supplied by the caller. The minimum cannot advance
   through this API.
3. Derives the next cursor from the latest current checkpoint record and
   explicit Pack/Seal choice. The complete reference set, its resolution,
   ownership, quiescence and currency are **caller preconditions**, not
   supplied by a static layout or mount check.
4. `Planner.reserve` and `reserve_batch` are immutable pure proposals.
   A batch returns a next hypothetical cursor only if every span fits;
   failure leaves the input state unchanged. A cursor exactly one ring
   past the oldest returns zero remaining pages and refuses any further
   record. This is a conservative page-capacity bound, not a byte quota,
   transaction-admission protocol, or durable reservation. It cannot
   authorize an actual journal append.

No storage writes, tail overwrites, checkpoint retirement, commit/undo
semantics, reinitialization, recovery simulation or runtime I/O are part
of this code. Strict/Witness/Standard existing code and defaults unchanged.

## Independent static native comparison

The exact #75 public synthetic fixture, pinned by SHA, is passed as log
bytes to Rust via stdin. Python independently resolves the native
$LogFile from the partition and uses the separately pinned DFIR parser
with recovery disabled. No partition or log is mounted, replayed or
written. The harness independently iterates each observed span, compares
all logical fragment epochs and offsets, payload lengths, flags, next
LSN and skipped suffix bytes. A payload fingerprint compares the two
read-only payload paths; input integrity uses the exact pinned SHA-256.
The existing #75 tail-specific logical resolution (page47 from physical
tail2) is scoped to this sample, not a generic recovery rule.

Final compiled code `8029c39` (Debian rustc 1.85.1; warnings denied),
[results.json](results.json):

| Check | Result |
|---|---:|
| Deterministic unit tests | 10/10 |
| Independent synthetic in-memory geometry span combinations | 27,944 |
| Raw DFIR historical records | 791 |
| Independent raw payload and header agreement | 790 |
| Observed packed successors, contiguous raw history | 789/789 |
| Multipage records in agreed raw history | 25 |
| Header-only first page in agreed raw history | 1 |
| Additional structurally confirmed checkpoint spans | 5 |
| Total exact fragment/placement/payload comparison rows | 795 |
| Total structural rows, including tail, retention and hypothetical batch | 798/798 |

One raw-parser payload at LSN 1,072,576 was truncated to 464 B because
logical page47 is physically all FF. The separately qualified #75
checkpoint-table lookup proves its complete 3,136-byte payload continuing
from page46 into tail2. It is included among the **five additional
checkpoint structural rows**, not counted as a raw-parser full-payload
agreement. Four other checkpoint records were not present in the
raw-visible history. No discrepancy is discarded silently.

At the observed checkpoint state, the conservative minimum from both
roots and four actual dirty-page dependencies is LSN 1,069,905. Latest
current LSN is 1,073,073. The computed first proposed LSN 1,073,093 maps to
page47:3624, matching the latest tail's actual reported next offset.
The **whole-page bound** including the current partial page is 502.
A purely hypothetical series of sizes 40, 112 and 3136 B gives next LSN
1,073,530 and a bound of 501 pages; these sizes are not native transaction
records or a proposed update to this media. The reference bytes remained
unchanged.

## Reproduce

From the repository root, with the matching host compiler, Python 3 and
the two exact public reference inputs linked in
[the #75 README](../standard-native-reference/README.md):

    W=research/native-lfs-wire
    R=research/native-lfs-placement
    O="$(mktemp -d)"
    rustc --edition=2021 -D warnings --crate-name native_lfs_wire --crate-type rlib "$W/lib.rs" -o "$O/libnative_lfs_wire.rlib"
    rustc --edition=2021 -D warnings --crate-name native_lfs_placement --crate-type rlib "$R/lib.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" -L dependency="$O" -o "$O/libnative_lfs_placement.rlib"
    rustc --edition=2021 -D warnings --test "$R/tests.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" --extern native_lfs_placement="$O/libnative_lfs_placement.rlib" -L dependency="$O" -o "$O/place-tests"
    "$O/place-tests"
    rustc --edition=2021 -D warnings "$R/trace.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" --extern native_lfs_placement="$O/libnative_lfs_placement.rlib" -L dependency="$O" -o "$O/place-trace"
    python3 "$R/verify.py" --archive /path/to/SampleTinyNtfsVolume.zip --dfir /path/to/dfir_ntfs/LogFile.py --trace-bin "$O/place-trace"

## Remaining gate

The native wire and reservation arithmetic are now reusable separately.
Before a real producer, resolve lifecycle authority from independently
generated native 4 KiB-cluster open/checkpoint/close references and a
verified publication algorithm: initial native client registration from
all-FF, partial-page tail alternation/promotion, dual-RSTR checkpoint
retention and lawful frontier advance, native redo/undo commit/forget
semantics, checked home/SI publication and final close after durable
metadata. The current planner intentionally cannot manufacture any of
those decisions, so it remains host-only. A useful next pure component
is an explicit dependency manifest for a candidate checkpoint (old roots
held and new table/record references accounted for), but the manifest
alone cannot authorize retirement or a clean marker. No crash qualification
or performance result changes here.
