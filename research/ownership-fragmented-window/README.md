# A wide native ownership exchange on originally noncontiguous files

The wide window exchange is now the same kernel path as real NTFS origin discovery. The relative target/scratch permutation intersects each original native span while emitting the actual FILE runlist. Physical DATA destinations likewise resolve through **both** original native extent vectors. Neither assumes first-LCN plus offset. A fresh ordinary mount looks up the control file through native root $I30, then validates the externally pinned registration and complete native ownership/admission just as in #44. The 16 MiB target and 256 KiB logical reserve are preallocated registered regular files. This is DATA COW with metadata redo, not DATA journaling.

In each of two independently formatted volumes (3 target and 2 reserve physical extents), a single identical compiled module issued eight actual 128 KiB buffered writes and six fsync calls across two writer sessions. Wrote across a true native boundary in **each** original owner, reversed a hot interval, and mixed separated ranges in one fsync. The seven durable windows were 64,32,32,32,32,32,32 pages; they are not an atomic whole-fsync promise. Each cold no-edit mount retained data, and an independent literal page permutation rebuilt the complete expected 128 MiB post-close volume (native DATA/FILEs, both private replicas and guards, bitmap, hidden scratch and untouched bytes). Actual output matched byte-for-byte, then both native files were read in a fresh stock ntfs3 kernel. This ordinary test does not qualify crash recovery, unrestricted volumes, or stock timestamp semantics. [Native geometries and checksums](ordinary.json).

Run normal qualification with the shared kernel toolchain and timing lock: `python3 research/ownership-fragmented-window/positive.py`. It creates its own regular images; no existing volume or device input.

## Two live native volumes, no global placement profile

The module's read-only authorization input may hold a bounded list of independently supplied registration digests. Native discovery binds the **selected registration to that superblock**, never global mutable offsets or an implicit “current disk.” Writer identity, native group addresses, checkpoint replicas, control cookie, namespace hiding and the asynchronous worker all follow the actual mount. Both successful unmount and error cleanup release the mount-owned registration. The externally pinned list is not a general registration utility.

The same loaded kernel module mounted two different 128 MiB images at the same time (shared vs split FILE geometry, different fragmented native runs), alternating writes and fsyncs between both; closing one never invalidated the other's open file. Four cold mounts per volume, with alternating mount/unmount order, 16 × 128 KiB pwrite, 12 fsync, 14 selected windows. The independent physical model reproduced both *entire* post-close images; a separate clean stock kernel read every target and scratch byte of both. [Normal evidence](two-mounts.json). This is interleaving between simultaneously mounted, independently enrolled volumes; not a disk-parallel throughput or crash test.

## File and reserve lengths come from the mounted volume

The new opt-in RWM1 format uses independently registered lengths, then derives and cross-checks both sizes from the two actual native nonresident FILEs. One native writer handles different dimensions; no rebuild per disk, page count or reserve size. The bounded relative span grammar has at most 32 entries per original side and stores no submitted physical addresses. This version admits only complete, uncompressed and fully allocated page-aligned files, up to 32 MiB for the target and 1 MiB for the logical reserve; it does not grow files or replace the allocator.

The same kernel module wrote two independently created 128 MiB volumes: 1,537+47 and 4,099+83 target/reserve pages. Each issued eight pwrite calls (92/164 KiB respectively), six fsync, crossed original native extent boundaries and finished exactly at EOF, then made a clean cold handoff. Real native ntfs3 read both complete files, including a partial final read buffer. Independent complete reconstructed images matched all bytes. A pure coordinate oracle tried 704 normal motions on 11 sizes (578 admitted, 126 hit the descriptor budget). The generated native-basis suite also checks physical span splits for multiple actual dimensions. [Results](runtime-geometries.json), [normal guest](geometry_positive.py). Distinct file sizes do not imply arbitrary media, DATA-WAL parity or crash qualification; runtime SI integration has its own version and test.

## Dynamic geometry and native content timestamps together

A separate versioned registration/record family joins the per-volume path above with the S content-time semantics from #43. Each successful mutating pwrite is ranked under the inode write lock and its actual bytes and wall time are associated under the relevant folio lock. For a selected writeback window the newest covered revision (or the previously durable one) gets stamped, independent of VCN order or wall-clock reversal. Target SI mtime/ctime participate in the same native FILE image; reserve timestamps and unrelated attributes are unchanged. This costs a dirty-stamp array of 16 bytes per registered target page, not another disk fence. It is not generic namespace, ownership/allocation or crash-recovery qualification.

On both dynamic fragment configurations, all eight genuine pwrite stamps matched the deliberately decreasing clock in fstat and survived cold remounts. The independent physical image reconstruction includes native SI, both replicas of H/D/C, DATA, maps and unrelated disk bytes; each full 128 MiB post-close volume matched byte-for-byte, and stock ntfs3 then read both native files. [Full ordinary evidence](stamped-geometries.json), [guest](stamped_positive.py). Historical timing rows without working SI are not relabeled.

### 16 MiB sequential, valid native SI, regular cold-close

On one initial genuinely fragmented split-FILE image, each round overwrote all 16 MiB in 128 × 128 KiB buffered writes and paid for 16 fsyncs plus final clean close/unmount (including native DATA and both SI fields). Only the deliberately versioned private control records differ between the two Road starting images. Latin order, freshly cloned volumes each time; before and after each run we checked full logical target and scratch, native runlists, native timestamps and unchanged bitmap. Both Road variants additionally handed off to a fresh stock ntfs3 reader. Stock writes do not rotate scratch; its actual native SI is checked rather than imitated.

| QEMU TCG variant | warm elapsed by paired round (ms) | cold through clean close (ms) | actual disk writes KiB / flushes |
| --- | --- | --- | --- |
| Road without SI (control) | 470, 361, 515 | 1126, 727, 784 | 16560 / 38 |
| Road with SI | 609, 473, 411 | 1002, 806, 1028 | 16560 / 38 |
| Stock ntfs3 | 201, 213, 218 | 238, 259, 260 | 16512 / 17 |

Stamped/stock warm elapsed **3.026, 2.225, 1.884×** (median 2.225×). Relative to the unstamped control it was **1.294, 1.311, 0.799×**; unchanged media traffic does not promise equal latency. Strict Road cold admission read 33,368 sectors vs stock 448. This is not a full-feature NTFS or physical-SSD comparison. [Raw timings, all 1,152 writes and 144 fsyncs](stamped-stream-latin.json).

## A preallocated file need not end on a page boundary

Another explicitly versioned S profile admits two existing, fully initialized ordinary FILEs whose logical EOFs expose the **same** positive prefix of their last allocated clusters. Both last clusters are reserved exclusively for the two terminal logical positions. An ordinary interior write may use the other reserve pages; a terminal write exchanges those terminal positions and preserves the destination allocation's existing invisible suffix. Unlike rounding the public length up, this never changes either native file's size. Native allocation, initialized length and logical length are checked separately. For unmatched tail lengths no such profile is promised; current code does not grow files.

On two independently formatted native volumes the same kernel handled terminal prefixes of 37 and 777 bytes, one-byte writes at the last byte, short overwrites crossing an original fragment/cluster boundary, and repeated terminal changes across two clean writable sessions. Each included 8 pwrite, 6 fsync acknowledgements, 7 actual decisions and 4 mounts. After checking normal EOF reads returned exactly their native visible lengths, both complete 128 MiB post-close images matched literal physical reconstruction (including both untouched physical suffixes, replay metadata and native SI); stock ntfs3 then read the exact two logical files. Pure positive model: 800 ordinary ownership transactions, 400 reaching EOF. [Measurements](matched-eof.json), [guest/reference](tail_exact.py). Clean qualification only.

### One DATA submission wave (no demonstrated material elapsed gain)

A transaction previously waited on each 32-page subgroup. The opt-in 4 KiB
extent backend prepares all coherent block-buffer references and BIOs first,
then submits its native contiguous ranges in one wave, drains all completions,
and only then proceeds to the unchanged DATA flush and separate decision
flush. Buffers are locked in sorted physical order; no user-chosen LBA, no
second cache and no cross-transaction lease. This only changes physical DATA
submission, not the on-volume format or the acceptance checks. In particular
this is metadata-redo S/COW, not logging every data byte twice.

Ordinary QEMU runs passed on both page-aligned sizes and both partial EOF
pairs: each complete 128 MiB physical postimage, native runlists, native SI
times, target, scratch, and stock ntfs3 read-only handoff were checked.
A separate rotated 3-way comparison ran 128 × 128 KiB against one existing
fragmented 16 MiB file; fsync every 1 MiB, ordinary close and unmount paid.
There were exactly 16 DATA batches, 4096 submitted pages and **19 actual
BIOs** in each candidate session. Flush counts and logical output unchanged:
38 and 16,560 KiB versus ntfs3's 17 and 16,512 KiB. Candidate / old Road
elapsed **0.894, 0.977, 1.097×**, no consistent improvement; candidate / native
1.484, 2.273, 2.202×. Do not equate fewer BIO submissions with lower latency.
Both Road choices used the identical binary and identical initial state in
each pair. See [raw trials and native checks](extent-submission-results.json).
No statement about real power-loss durability or hardware performance.

    python3 research/ownership-fragmented-window/extent_positive.py aligned
    python3 research/ownership-fragmented-window/extent_positive.py eof
    python3 research/ownership-fragmented-window/extent_positive.py latin

### A certificate for this transaction's actual native runs

After building the next FILE, an independent C cursor now walks the original
two fragmented native stream bases and the complete relative target schedule,
producing at most 32 canonical physical runs. It checks every maximal run
against the separate parsed future FILE and accepts only exact complete
coverage. After the usual full allocation/owner audit the actual DATA submitter
uses those same verified spans. The plan is cleared at completion and never
reused to admit a different transaction or volume. The partial-EOF adapter
uses the same disposable plan to preserve the physical suffix. Four native
images (two aligned, two partial) passed full expected-image and stock-read
checks. There is no new wire format, checksum shortcut or cached census.

A diagnostic build timed 11 non-overlapping intervals *inside* the 16 actual
1 MiB commits. These are elapsed times in a multitasking QEMU guest, not CPU
cycles. Original page-wise checks: native-map stage totals 9.4 and 13.1 ms;
fresh-run checks: 16.6 and 1.5 ms. Total fsync time 211 / 441 vs 240 / 194 ms
in these two non-interleaved diagnostic runs; insufficient for a speed claim.
On the original layout the DATA submit stage used 43/86 ms, the separate
DATA flush 9/12 ms, and the decision (includes both metadata writes and its
durability fence) 51/57 ms. The two fastest possible hot checks are not a
substitute for paying the rest of the commit. The admission interval also
includes allocating the temporary workspaces and appeared particularly noisy.
[All cases, initial maps and per-epoch timings](per-commit-stage-results.json).

    python3 research/ownership-fragmented-window/fresh_projection.py aligned
    python3 research/ownership-fragmented-window/fresh_projection.py eof
    python3 research/ownership-fragmented-window/commit_profile.py
    python3 research/ownership-fragmented-window/fresh_projection.py profile

### Actual cross-engine matched workload: DATA COW / full DATA-WAL / stock

One common guest program (not three similar scripts) used one 16 MiB native
target with three original extents, a genuine two-extent 1 MiB reserve, and
two already allocated private arenas. F was built from exact private #47
`d2d4fb34d9c3842d5d2cc3205a433222dd5fbb38` with DATA-WAL, real native
mtime/ctime and the pipelined normal HOME policy. S was the stamped native
ownership mode with its ordinary 128 KiB DATA submission (not the optional
extent or combined-barrier experiments). Every call on all three engines uses
O_RDWR; fsync boundaries and contents are identical. Times include final
close and unmount. Each cold number also includes the mount and first open.

**Seed difference, not hidden:** S explicitly refuses any reserved redo
filename. To preserve this check all three start with a physically allocated
dormant 16,875,520-byte F arena. On the F copy only, stock ntfs3 normally
renames that single file and F normally initializes it *before* timing. The
arena retained the same native inode, sequence, size, and exact runlist; both
user files had identical initial native runlists, SI and payload; the allocation
bitmap was identical. S and stock start byte-for-byte identical. The initial F
private directory/arena bytes do differ; SHA256s are included. S reserve data
changes as specified by ownership rotation; F and stock leave it unchanged.

| Application profile | Driver | Warm through unmount, ms (three rounds) | Cold through unmount, ms | Written KiB / flushes |
| --- | --- | --- | --- | --- |
| 128 × 128 KiB; fsync per 1 MiB | S, COW | 954 / 547 / 772 | 1410 / 991 / 1229 | 16560 / 38 |
| Same | F, full DATA-WAL | 1627 / 1052 / 1362 | 1980 / 1276 / 1603 | 33092 / 34 |
| Same | ntfs3 | 211 / 212 / 225 | 256 / 269 / 272 | 16512 / 17 |
| 64 × 16 KiB; fsync each | S, COW | 770 / 406 / 544 | 1374 / 899 / 1106 | 1600 / 136 |
| Same | F, full DATA-WAL | 214 / 232 / 234 | 415 / 413 / 440 | 3076 / 130 |
| Same | ntfs3 | 219 / 149 / 161 | 320 / 207 / 332 | 1536 / 65 |

The ranking genuinely flips by workload: F's warm elapsed / native is
**0.980 / 1.556 / 1.454×** for the fsync-each case but **7.702 / 4.966 /
6.047×** for bulk. S makes the bulk writes almost one-for-one with native by
physical bytes but still takes **4.516 / 2.582 / 3.426×** the time on these
guests. No general near-native speed or equal power-loss guarantees follow.
S/stock media traffic and F/stock latency on one fine-grained round are not
interchangeable speed claims. Every one of the eighteen results verifies the
complete target, reserve, native mapping and native SI. The last S and F
images of each profile had independent stock-ntfs3 read-only handoffs.
[Per-call raw timings, native geometry, seed and module identities](same-input-S-F-stock.json).

    ROADNTFS_V4_CHECKOUT=/path/to/clean/exact-47 python3 research/ownership-fragmented-window/common_matrix.py
