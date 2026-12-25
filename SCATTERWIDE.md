# Experimental bounded wider raw scatter staging

The stable 32-slot `experimental_buffered_data` mode remains the default.
Marker-free raw mounts can explicitly opt into `experimental_buffered_slots=64`
or `experimental_buffered_slots=128`. The option is valid only with
`experimental_buffered_data` on a supported writable volume; strict
`experimental_journal` / `experimental_deferred_data` remain limited to their
original 128 KiB contiguous journal window and on-disk recovery format. No
metadata mutation, allocation, direct I/O, mmap, or undo guarantee is added to
raw staging. Do not mount real valuable volumes with this prototype.

## Implementation and safety

Each raw mount has at most one pending inode and N distinct logical allocated
4 KiB slots. The existing per-syscall checked Rust plan stays limited to 32
blocks. Slot metadata is allocated separately only on a raw staging mount;
strict journal retains its original fixed 32-entry plan. No active slot-table
copy is required for each syscall. Tentative new slots use inactive tail
metadata and bytes, and old coverage/data are modified only after every new
partial-slot RMW read has succeeded. An error in this phase leaves the previous
accepted window intact. If a request would overflow capacity, drain only the
previous published window before retrying the entire new request; tentative
new slots never participate in that drain.

At drain, independently revalidate the exact requested byte interval and
physical plan of every slot through Rust, rejecting duplicate logical or
physical addresses. Invalidate affected clean file cache runs in logical
order. The C physical buffer-head batch validates all addresses, locks in
sorted physical order, preserves original slot-to-data association, submits
and waits for all dirty buffers. Expanded raw mounts preallocate large batch
bookkeeping so no large kernel stack arrays nor new post-accept bookkeeping
allocations are required. The actual buffer-head/cache allocations may still
fail and such failures are reported/latching. The block layer can merge or
split requests; neither a single BIO nor ordering inside the batch is assumed.
No device cache flush occurs at raw capacity/read/other-inode drain; only
explicit durability events (fsync/syncfs/umount/O_DSYNC) flush. A crash or I/O
error before successful durability may leave partial old/new target data, with
no undo. This is the same contract as stable raw staging.

Active mounts with different capacities cannot silently share or reconfigure
the live mode. A normalized default32 and explicit32 are equivalent; 64 and
128 require matching options. All prior active journal/raw/RO mode guards
remain in force.

## Requested bounded memory (verified x86_64 module BTF sizes)

`struct rntfs_raw_pending` = 16 bytes, each slot = 24 bytes,
`struct rntfs_raw_batch` = 2176 bytes (allocated only above 32 slots).
The requested staging allocation amounts before allocator rounding are:

| Slots | Data buffer | Slot metadata | Large batch | Total |
|---:|---:|---:|---:|---:|
| 32 | 131072 B | 784 B | 0 B | 131856 B |
| 64 | 262144 B | 1552 B | 2176 B | 265872 B |
| 128 | 524288 B | 3088 B | 2176 B | 529552 B |

Moving raw-only arrays out of the superblock shrinks `rntfs_pending` from
704 to 328 bytes and `rntfs_sb` from 792 to 416 bytes on this build. Normal
filesystem block/page cache and allocator slab rounding are separate from
these exact requested allocations; this table is not measured system RSS.

## Reproduction

`RNTFS_CPUSET=6-7 python scripts/scatterwide-test.py` uses only freshly made
private regular NTFS image clones, actual module load/mount in QEMU, explicit
cut markers, independent whole-image expected data (or old/new mixtures only
at the intended raw target blocks on failed/unsynced paths), read-only native
ntfs3 mount and independent ntfscat checks. No host mounting/module loading.

`RNTFS_CPUSET=6-7 python scripts/scatterwide-bench.py` benchmarks the exact
prior local stable source `f7d0a4b` module (`stable32`), new `raw32`, `raw64`,
`raw128` and stock `ntfs3` in one QEMU guest with identical initial files and
nine workloads. Each mode occupies every order position once in five rotated
repeats. The identically named Rust modules are unloaded/reloaded only in the
guest between drivers, outside the timed section. Timing includes accepted
pwrite calls plus final successful fsync; O_DSYNC uses its normal synchronous
semantics. Exact payload verification is outside timing, and every new/custom
volume must equal the independent expected whole-image bytes; stock native
must return the same payload. The stable module is copied read-only from the
separate local staging-integrate checkout after source and freshness checks;
its SHA256 is recorded. No throughput is compared across different guests
without paired same-guest reference results.

## Observed results (three actual same-guest boots)

All 22 expanded raw mode cases passed, including large-batch target and
flush EIO, rejected multi-block/new-slot RMW cases, capacity crossing with
old/new mixtures only at known targets, explicit durable fsync/syncfs,
sparse allocated islands and hole refusal, and mode mismatch. Default32
raw and strict deferred full existing suites passed; 56/56 parser unit tests
and actual RO mount/read/malformed checks passed. All three benchmark boots
passed exact custom whole-image and stock payload assertions.

See `evidence/scatterwide/bench-report.md` and the complete 675 sample TSV.
The 128-slot window improves every median versus the exact previous stable
32-slot module (1–17% for most workloads, 2.08x for repeated random writes
to the 64-block working set). It does not consistently beat native ntfs3:
small partial writes and O_DSYNC are 1.24x and 1.13x faster respectively;
128 unique random writes and long partial writes are near parity; repeated
random working-set writes are 1.06x faster on the combined median, but one
boot was essentially tied. Native remains 1.4–1.85x faster on several
sequential/wide unique-block workloads. This test is limited to allocated
file data, not full NTFS metadata and journaling equivalence. 64 slots gives
most of the repeated-working-set win with about half the requested staging
memory, while 128 buys modest additional sequential improvement. The
unchanged default32 and explicit capacity option preserve existing users'
window and unsynced durability expectations.
