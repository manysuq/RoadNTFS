# Standard: two-target admission before concurrent fsync

## Result and boundary

This is an audit of the actual checked Standard path produced by the #93
staging script, not a new driver implementation or a benchmark of concurrent
fsync. No core source, kernel module, receipt, error policy, or durability
semantics are changed. This experiment is independent of the native
ledger/restart research in #95–#102. Standard still refuses dirty volumes; it
does not acquire native recovery from those models.

The current staged driver admits exactly one writable inode. Removing the
mount-wide locks cannot produce two independent checked fsync operations:
the second inode cannot enter the checked write path at all. The next precise
prototype is a separately qualified two-target registration using the same
locked writer. The synthetic native geometry experiment below demonstrates
both a feasible separation and a real counterexample to inode-only admission.

## Reproduction

From the repository root, with Python 3, a C compiler and the already
extracted matching ntfsprogs/libntfs-3g 2026.11.30 packages:

```sh
sh research/standard-concurrency-audit/run.sh /path/to/usr/bin /path/to/usr/lib /path/to/usr/include
```

The runner uses temporary files, regenerates the exact historical staged
source, validates pinned source and historical measurement hashes, and
compares both generated JSON documents against the committed evidence.
The fixture helper only opens a freshly generated 128 MiB regular image
with a size and link/type gate. No privileged mounts, device arguments,
real disks, external images or Windows installation are needed. The
fixture's NTFS operations are performed by the native userspace library
and official tools on that image. No binary artifacts or images are
published. The two results are deterministic for the tested tool version.

The actual run on the Pi used the previously extracted Arch Linux ARM
packages ntfsprogs and libntfs-3g 2026.11.30-1 aarch64. The earlier #100
package audit recorded SHA-256 values
`5ed4484299c8e015b4f737349f003f21c877b76b3db1b55d6a16c3ba5f3efdf8`
and `3ef56f8b90c2a35ee5b16d95dfd2762073a04662fa414456c4570eb17d32f431`
respectively from the existing package metadata. These hashes are package
provenance, not hashes of arbitrary tools installed by a reader.

## Actual admitted scope and lock/error contract

`audit.py` checks source hashes, ordered anchors and source locations for 14
structural invariant sets. It uses generated #93 sources instead of treating
line locations in the un-staged tree as the active implementation.

- `rntfs_write_iter` enters `typed_buffered_write_iter`. The latter
  rejects any inode other than the registered `SWAP_TARGET` before dirtying
  it. `typed_map` verifies the inode+sequence, one hardlink, exact fixed size,
  parser and physical mapping. `typed_pin` and the commit path are also
  singleton. There are zero independent admissible writable inode pairs.
  Two byte ranges on the one inode are not two independent owners.
- `rntfs_fsync` holds the inode lock across `file_write_and_wait_range`
  and the error check. The mount's `buffered_wb_lock` protects the single
  borrowed writeback/extent workspace. `typed_buffered_commit` takes the
  mount `write_lock`, validates the pinned mapping and borrowed folios,
  and enters `standard_publish_locked` under that lock.
- The ordinary checked sequence is scope/typed-map admission, durable DIRTY
  guard before first mutation, one prepared owner/token, existing checked
  DATA completions, exact native FILE plus selected external INDX paired
  writeback, checked device fence, exact successor readback/error checks,
  publication of the typed/private expected successor, and rank/tick
  advancement. Changing the data writer is not part of this proposal.
  The independent predecessor and successor checks remain authoritative.
- The mount-wide `write_failed` latch propagates error to both the mapping
  and the superblock errseq. Subsequent fsync reports EIO once latched.
  Clean guard publication only occurs at checked shutdown after draining
  the mapping without error; a failed/uncertain operation must not permit
  clean remount. A zero return from a no-data fsync on an unsupported inode
  is not evidence that a checked write completed.
- The current single dirty rank/timestamp table, `buffered_work` and
  `extent_io` borrows, `standard_admitted`, direct expected/live/scratch,
  and single native transaction owner lease are shared state, not independent
  per-inode contexts. Putting a second mutex around aliasing state is not
  independent ownership.

The complete exact source fingerprints and anchors are in
[audit-results.json](audit-results.json). The source is not inferred from
timings.

## Real historical serial occupancy, not contention

The parser verifies 48 Road arms and 16 stock arms in the committed #93
matched serial matrices. The inputs have identical generated seeds/guest
and 1 MiB offered writes (64 × 16 KiB), four trials per case/mode, with
64 (g1) or 16 (g4) fsync calls. Source matrix SHA-256 values are pinned.
The recorded Road arms have exact images, native readonly verification
and direct reopen, zero warm reads, hot ordinary scope with no fallback,
and checked flush counts 66/18 versus stock 65/17.

The following selects the best existing warm median in each case across
the three previously tested Road modes. Locked time comes from the actual
historical successful `standard_publish_locked` phase timer, inside the
mount write lock. It excludes time waiting to acquire the lock, outer
validation outside this timer, lock release, failures and cold mount.
This is **not** a measurement of concurrency, lock contention, or an
estimate of speed after a lock removal.

| Case | Best existing Road | Road warm ms | Locked successful publish ms | Median per-arm locked share | Stock warm ms | Road / stock fsync p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| g1 sparse | compiled-wave | 125.27 | 95.93 | 77.21% | 85.45 | 1.77 / 1.37 |
| g1 dense | owned | 136.25 | 104.77 | 76.29% | 94.93 | 2.99 / 1.78 |
| g4 sparse | compiled-wave | 65.49 | 39.77 | 60.71% | 54.37 | 17.49 / 11.76 |
| g4 dense | owned | 67.66 | 42.07 | 62.18% | 50.25 | 18.93 / 12.19 |

The locked share is the median of the four paired fractions; p95 is the
median of per-trial nearest-rank p95 values (g4 has only 16 calls, so p95
equals the largest sample within each trial). Ratios of individual medians
are not necessarily median paired ratios. At g1, successful locked work
alone is 1.123× or 1.104× the complete stock warm median. In 3/4 sparse
trials and 2/4 dense trials, it is longer than the corresponding stock
trial's entire warm time. Thus reducing wait alone at these measured
service times cannot close serial parity. Phase medians for the two best
g1 cases are given in the JSON; they show material DATA and native times
work as well as scope/guard/stamp. No category is automatically dispensable.

## Physical admission experiment: two files are not enough

`make_dirs.c` creates two directories with real external $I30 leaves
and two distinct 16 MiB targets, with different creation orders.
`fixture.py` independently decodes raw boot, FILE/USA, resident and
nonresident attributes, DATA mapping, target parent and external INDX,
allocated cluster bitmap and MFT bitmap ownership. It checks the complete
initialized MFT census, all nonresident runs, primary/mirror geometry,
parent/path linkage, one hardlink and fully initialized exact fixed DATA.
On each actual image there are 92 initialized MFT records, 47 allocated
records and 8,835 uniquely owned physical clusters. It also checks native
NTFS3.1 and the fresh all-FF native $LogFile; the fixture supplies no
recovery authority. The independent userspace tools ntfsls, ntfsinfo,
ntfscluster and ntfscat confirm the file and directory data, both bitmaps,
and the USA-decoded external index. Neither the fixture nor the projected
scope is a Standard grant.

| Layout | Target FILE (parent) A/B | Target FILE 4K groups | Parent FILE groups | External INDX LCNs | Cross-target conflict |
| --- | --- | --- | --- | --- | --- |
| interleaved directory/target creation | 77 (64) / 91 (78) | 23 / 26 | 20 / 23 | 16896 / 20992 | A writes group 23 while B needs its parent from group 23 |
| both parents created first | 78 (64) / 91 (65) | 23 / 26 | 20 / 20 | 16896 / 20992 | none in the projected physical roles |

Every index leaf and every target DATA run is genuinely allocated by the
NTFS writer, not a hand-assigned LCN. In the first layout there is no
write/write collision, but A's FILE77 and B's parent FILE78 share one
physical MFT cohort. Comparing target inodes and two index-leaf offsets
would incorrectly classify it as independent.

The second layout gives distinct 4K target FILE and external INDX units,
and separate DATA runs: A VCN0/LCN4201/4096 clusters and B
VCN0/LCN20993/4096 clusters. Shared parent and root dependencies are read
only for the proposed fixed-size, no-namespace-change scope. Dirty guard
primary/mirror LCNs 4/16383 do not overlap either target output. These
are mount lifetime shared dependencies, not per-file writable concurrency.

The projected structural read set is 43 pages per target, 41 shared,
45 in union (184,320 bytes versus 352,256 bytes if counted twice).
These are actual physical locations from these fixtures, not the existing
#93 81/82-page admitted scope. The RTL5 private control/reserve grant
and its dependencies are not present in the new fixtures. Full initial
ownership census is separate. This cannot mount the current Standard
driver as a two-target workload.

## Next prototype: qualify two targets under the old lock first

1. **Separate versioned grant**. Define an explicit bounded two-target
   registration, leaving the old one-target ABI and default untouched.
   It must carry both inode+sequence identities, the exact qualified
   fixed length and complete initialized DATA maps, FILE cohort identities
   and exact parent FILE/I30 root/path/external leaf, and independently
   validated control/reserve, bitmap and primary/mirror dirty guard
   identities. The old RTL5 state, fixed three-ID binding, single
   SWAP_TARGET, range_side/rphys/fragment basis, and root-5 shape cannot
   be widened just by changing an inode comparison. Give the next actual
   QEMU fixture all newly qualified origin/control/reserve state, then
   repeat the full cross-check and census.
2. **One ownership snapshot, explicit physical roles**. Build a single
   initial full union capture and independent expectation for both
   targets and mount-global dependencies. Canonicalize exact physical
   4KiB groups, require whole DATA map disjointness and reject any W/W
   or either W/R collision (including parent-FILE alias demonstrated in
   the negative fixture and same directory leaf). Shared root/parent
   groups are allowed only as proven immutable read dependencies for this
   restricted mode. No namespace or allocation mutation, hardlinks,
   unsupported attribute lists/compression/sparse maps, stale sequence
   or map changes. Revalidate qualified scope and predecessor on existing
   authority before any checked mutation. Global DIRTY guard must be
   durable before either target's first checked DATA submission.
3. **Retain serial proof first**. One Rust-owned expected union and one
   active prepared lease; explicit per-target locators, compiled timestamp
   state, inode pin, parser+mapping and dirtystamp rank/ticks. Do not fork
   two mutable engines that independently own the same live cohort.
   Select the descriptor at each typed admission/commit, validate identity,
   then operate against the single owner. Keep global write_lock and
   buffered_wb_lock and one borrowed WB/extent workspace. Same checked
   DATA sink, FILE/INDX paired write, fence and independent exact
   predecessor/successor checks; maintain error latch and errseq for the
   mount and all affected mappings. Shutdown drains both pins/mappings;
   only after both are known clean may it publish clean guard and release
   both. Do not add a fallback after a partial mutation.
4. **Real first gate**. Under that exact lock scheme, run the two
   qualified positive targets in QEMU and independently derive the
   expected full 128 MiB postimage, accounting for both DATA payloads,
   native SI/FN, parent I30/USA, and global guards. Inspect raw equality,
   verified stock native readonly reopening of both, checked clean reopen
   of both and single-target regression. Test refusal of unknown target,
   stale sequence, overlapping extent, shared leaf, the interleaved
   parent-read collision, dirty volume, changed map/bitmap and grant
   identity. Check successful exact pwrite before every counted fsync.
   Two threads use distinct file descriptors and fixed disjoint offsets,
   ready barriers and equal aggregate offered bytes and writes versus
   stock. Compare one and two producers, g1 and g4, counterbalanced
   repetitions, wall throughput and per-member p50/p95/p99 (report small
   sample limitations). Instrument actual inode/WB/mount lock wait and
   hold separately, checked submissions/completions/fences and independent
   FILE/INDX/home comparisons. Inject failures where the existing writer
   checks DATA A/B, FILE A/B, I30 A/B, global DIRTY/CLEAN guard and device
   flush; check no false acknowledgment, no clean mark after partial
   error, no retry after partial, mount error latch and dirty remount
   refusal. This is a gate, not evidence that those tests already passed.
5. **Only then investigate group receive in Standard**. If the measured
   second-target baseline shows a useful opportunity, separate borrowed
   WB capture storage so two genuinely ready disjoint epochs can coexist.
   A single coordinator still owns the expected snapshot/leases and
   guard. Join both existing checked DATA completions before admitting
   the complete four-group native metadata wave, then one checked fence,
   exact successor readback/error checks for each and central publication
   of the union. Keep references/writeback accounting to completion,
   with separately verified receipts. Initially any uncertain member or
   global error latches the mount and fails the whole group; no member
   gets ACK based solely on another member's flush. Do not change
   sequential semantics or wait indefinitely, and do not conflate dirty
   refusal with journal recovery. The existing actual paired wave is two
   metadata groups, not a proof of a larger wave.

For equal pre-existing ordinary epochs, Standard currently uses n+2
checked fences, including session dirty/clean guard fences. If pairs
are genuinely ready, a successful coalesced plan could use ceil(n/2)+2
instead; at one producer no change. This is a possible *aggregate*
budget, conditional on the later tests, not a current measured speedup
or the different two-phase native ledger model.

## Concrete cost and stop point

- Each ordinary successful epoch currently writes its two 4KiB native
  metadata groups (8KiB), in addition to the actual data. Two separate
  targets would have four such groups (16KiB total) plus data. Global
  dirty/clean guards contribute four 4KiB writes per successful session.
- At a qualified 16 MiB target, 4,096 entries of the existing 16-byte
  rank/ticks dirtystamp table cost 64 KiB. A second target therefore
  requires another 64 KiB of that table. Retain one WB workspace in
  the first baseline. Coexisting capture later requires at least
  another 96 KiB merely for three sets of 4,096 eight-byte folio/plan/
  sorted entries (on 64-bit); this is a lower estimate before item
  structures, scratch, parser/extent/lease objects. At least about
  160 KiB additional for stamp plus those capture arrays, not a measured
  complete RAM footprint.
- Historical #93 owner requested workspace is 9,504 bytes (the older
  path requested 44,840). The existing complete expected cohort is
  2,475,806 bytes sparse / 3,734,630 dense. Avoid silently doubling that
  canonical authority; measure the actual union in the new grant.

There is no trustworthy concurrent Standard QEMU throughput or fault
result yet. The driver admits one target, and the cloud executor was
unstable in this stage. The Pi provided a repeatable native geometry
test but did not have the kernel/QEMU build and execution toolchain
ready. No new runtime or module was built/installed. The next concrete
implementation stage is the bounded two-target checked registration and
serial lock baseline, before any lock-scope optimization. Do not promote
this audit to a claim of speedup or recovery.
