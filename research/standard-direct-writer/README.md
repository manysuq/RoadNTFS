# Direct Standard: bounded dirty-gated native writer experiment

Separate opt-in laboratory candidate after the physically RO #83/#84 gates.
Development checkpoint, no writable qualification yet. Existing frozen-SI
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

