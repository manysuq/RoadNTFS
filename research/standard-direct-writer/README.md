# Direct Standard: bounded dirty-gated native writer experiment

Separate opt-in laboratory candidate after the physically RO #83/#84 gates.
Ordinary clean synthetic writable qualification below; no crash or real-device qualification. Existing frozen-SI
Standard, Strict and Witness modes unchanged; no native LogFile write or
crash-recovery claim. Synthetic exclusive QEMU cohort only, no real disks.

First actual ordinary single-write sparse synthetic QEMU smoke: module built
from a3e6649 (SHA256 814bd7e7b17e21b330f03b7de3eb70fc4b148f324813dbd76f8f2af01637ed26).
16 KiB pwrite, checked fsync, ordinary unmount. Full 128 MiB postimage
byte exact against independent native DATA/SI/FILENAME/I30/dirty guard
oracle, 6 metadata group writes and 3 checked flushes, dirty primary+mirror
set and freshly cleared (USA 2→4), then native ntfs3 read-only reopen and
new Direct clean mount/read/unmount with no metadata writes; full image
unchanged on both reopens. Development smoke only, matched matrix pending.

## First complete matched native writer matrix

Source a3e6649, exact staged source manifest below; kernel module
SHA256 814bd7e7b17e21b330f03b7de3eb70fc4b148f324813dbd76f8f2af01637ed26.
Linux 7.3.8-arch1-1, Rust 1.100.1, QEMU 10.0.13 TCG. Four matched
ordinary pairs, two each sparse/dense, order alternated. Same regular
128 MiB input clones; 64 serial aligned high-entropy 16 KiB pwrite +
checked fsync (1 MiB written by userspace), no namespace changes.
Each Road complete 128 MiB image matched an independent full native
raw-write oracle including every target FILE and selected INDX USA
generation, complete root/I30 and both guard groups. Each stock/road
postimage native target DATA, reserve, volume bitmap exact and stock
read-only reopen passed; Road also clean direct reopen with the same
original independently pinned initial seed, full current clean
admission and native target readback, no metadata writes. All stock
and Road target SI mtime/ctime and both FILE_NAME and I30 duplicate
fields match each arm's live fstat timestamps and native allocation
effects (not identical wall clocks). Road all-FF native $LogFile and
its private RTL5 controls unchanged. No hidden durability downgrade:
Direct is explicitly unlogged dirty-gated ordinary fixed DATA+native
timestamp update only; neither strict exact old/new after interruption
nor native LogFile recovery promised.

| profile/trial | Road fsync sum ms | stock ms | Road warm ms | stock warm ms | Road/stock KiB written | Road/stock flush |
|---|---:|---:|---:|---:|---:|---:|
| sparse/1 | 347.05 | 57.31 | 375.41 | 76.65 | 1552/1480 | 66/65 |
| sparse/2 | 341.77 | 43.78 | 368.54 | 61.62 | 1552/1376 | 66/65 |
| dense/1 | 2992.93 | 65.08 | 3026.71 | 86.44 | 1552/1536 | 66/65 |
| dense/2 | 2791.24 | 44.09 | 2823.77 | 63.74 | 1552/1368 | 66/65 |

Road wrote exactly 132 metadata pages (64 × SI/FN FILE group+selected
INDX, plus dirty/clean guard pair each), 256 DATA pages, 66 checked
flushes and two guard transitions in every trial. Zero errors, clean
current guard USA 2→4, target and index independently advanced 64.
All 65 complete current-cohort preflights (64 writes and close) agree
with the independently derived #84 plan bytes/pages, all hot in these
runs; complete raw images untouched by each read/reopen. Timing
shows no parity yet; this is the first actual native-write correctness
milestone. Raw rows in matrix-results.json.

| profile/trial | complete compare ms | exact candidate prepare ms | checked metadata+flush ms |
|---|---:|---:|---:|
| sparse/1 | 105.67 | 120.84 | 52.68 |
| sparse/2 | 110.29 | 118.29 | 45.61 |
| dense/1 | 176.24 | 2615.89 | 65.19 |
| dense/2 | 176.47 | 2418.42 | 60.17 |

Dense preparation dominates; every candidate currently re-walks the
full 1049-key directory tree and independently re-admits the full
successor tree, including repeated UpCase validation. This is the
next substantive optimization, NOT dropping the current byte proof.
At initial full admission retain exact target SI/FILE_NAME field and
selected external I30 key/duplicate offsets, owner/sequence and
shape. Subsequent exact full cohort comparison proves the current
unchanged mapping, names, order and all bystanders; the only allowed
candidate modifies the 56-byte duplicate fields (not key identity or
folded name/structure) plus actual current valid USA. Independently
check exact local current→future FILE and INDX bytes and semantic
duplicate consistency, with full shadow admission first. This should
remove dense repeated tree work while retaining exact authority and
dirty/fence contract. Secondary duplicated canonical #74 live census
may be logically subsumed only by exact equality proof from the full
current #82/#84 input, not a stale lease. Keep explicit controls.


## Lifecycle and post-clean write qualification

The only new standalone writer is `rntfsdirectstd`, with explicit
`standard_native_direct` profile flag, two existing trusted seed pins
and a distinct synthetic-writer initramfs grant. The 128 MiB regular
QEMU vda/virtio cohort must be exclusive within the test guest. This
grant is not proof of hardware atomicity or Linux raw-device writer
exclusion; do not use on real disks. Default and prior Strict/Witness/
frozen-SI Standard source paths unchanged. Scope only one registered
existing fixed allocated archived DATA, aligned writes, external I30,
no growth, truncation, namespace change, mmap/direct I/O, arbitrary
metadata writes or native LogFile production/replay.

Full initial current capture #83, cross-pin to original RTL5 initial
boot, native target/reserve and control home, primary/mirror, fully
current clean native #82 admission, original complete #74 origin
census and exact controls. Re-admission of changed clean metadata
uses external trusted seed with fresh native FILE/INDX USA, not old
raw equality. Each write checks the whole current exact live plan
including every immutable bystander, all current target/root/I30,
both bitmaps, complete native log, control and guard, then original
#74 canonical origin/home controls. No stale certificate. All
candidate descriptors off stack and independently borrowed; no
retained references into temporary workspace.

The sink prepares exactly two metadata groups from actual current
validated native state, cross-checks both wire and physical plan
coordinates, and compares whole predecessor under live folio/BH locks,
then marks exactly the admitted native group dirty. Kernel
[v7.3.8 fs/buffer.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/buffer.c)
(SHA256 a7b943a21b7c7b8d6c9f83e794705a59db876bf325371005326557b91ce0c10f)
marks both BH and folio dirty; do not manually clear dirty state or
use sync_dirty_buffer alone. Kernel
[v7.3.8 block/fops.c](https://github.com/gregkh/linux/blob/v7.3.8/block/fops.c)
(SHA256 f94d344207f8913473e1bea9c6e5c923b849e35aa8830478d64738e515115095)
uses block_write_full_folio with BH lock for block-device mapping
writeback. The narrow sink uses checked filemap_write_and_wait_range
of the exact one-group range and checks all completions, then checked
blkdev_issue_flush, exact successor re-read under current locks,
only then updates private expected cohort. No generic raw sink enabled.
First matching dirty guard pair stable before any DATA submission;
DATA completes, then checked native SI/FN and I30 completion+flush
before fsync returns. Per-folio max-rank persisted timestamps cannot
regress due to out-of-order WB. Dirty stays through entire mount.
On an error, the existing mount write-failed latch prevents further
admission/acknowledged writes, and no clean transition is attempted;
after failed/ambiguous clear the on-media guard may be inconsistent,
not claimed clean. Only ordinary exclusive VFS shutdown after sync
and complete current proof can freshly clear both dirty guards,
check completion/flush and re-read resulting bytes. A clean mount
never writes guard on pure read. The VFS kill_sb API is void;
a clean-close error is logged and latched, not reported as on-media
clean. No interrupted-operation/crash-recovery qualification.

All 13/13 prior native unit regressions passed on the actual writer
source with -D warnings. Actual kernel own-frame observations:
direct prepare wrapper 152 B, prepare_pair 1864 B, parent next_in
984 B, checked 3672 B, walk 3656 B (excluding pushes/nested kernel
frames); not a blanket maximum call-chain proof.

Additional two-session ordinary clean write test (second-session
results file), sparse and dense, original external pin unchanged.
After first 16 KiB write/fsync, native full exact postimage and
stock RO reopen, mount the already modified clean image again with
same trusted seeds, write 16 KiB to a different location, checked
fsync/normal unmount. Full 128 MiB second postimage independently
predicted from actual prior native state (not initial USA), exact
native DATA/SI/FN/selected I30 and clean guard. Both densities guard
USA 2→4→6 across the two clean sessions; each session writes 6
metadata groups and checks 3 flushes. Native stock RO readback and
Direct clean reopen again, complete images unchanged on readback.
This verifies actual continued native writes after a normal clean
reopen, not only read-only verification of the first write.

