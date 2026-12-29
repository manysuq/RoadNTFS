# Conditional mutation authority for the live native census (design only)

Status: **no admission fast path implemented or enabled**. The unchanged
full-input comparator from #69 is the reference. This analysis is about
native metadata ownership/equality, separately from Witness-S's atomic-unit
and persistence contract. A write-exclusion guarantee is not atomic DATA
I/O, and does not qualify WSCLEAN1 recovery. The current virtio-blk atomic
minimum/maximum are still 0/0.

## 1. Precisely what is being proved

At each registered S/F admission, `native_future_admit()` checks the current
checkpoint/HOME, builds the checked future FILE parser, proves its mapping,
and calls `origin_audit()`. The latter runs `rntfs_typed_audit()`.

Its canonical input is `X = (R, B_m, B_v, K)`:

* R is every initialized logical MFT record byte, including free records
  and live bystanders. The resolver uses the checked MFT map. In the fixed
  registered profile, only the pre-existing origin and $Volume guard group
  substitutions use immutable canonical seed bytes rather than current
  disk bytes; their real native blocks have separate current checks.
* B_m and B_v are the exact current relevant prefixes of the MFT allocation
  bitmap and volume cluster bitmap. Their extents are derived from the
  canonical records 0 and 6.
* K is the complete zero-padded serialized context: geometry, MFT map
  (including its entire fixed backing array), owner ids/sequences, origin
  extents, guards, control, bitmap locators, and the other inputs to
  `census_key()`.

On the first audit or mismatch, the original validator checks the complete
captured inputs. It checks all allocated/deleted-record agreement, FILE
validity, nonresident attribute runs, absence of unqualified list/extension
records, anchors, expected mappings, and exclusive ownership of all
protected extents. #59 reused that result only when all current X bytes
equaled the earlier certified X. #67 cached construction of deterministic
artifacts, #68 grouped DATA transport, #69 compared fresh coherent folios;
none replaced this whole comparison.

For a proposed shortcut, let A be that deterministic validation, V the
previously validated canonical vector, and I the set of byte intervals
that the current path would inspect. If an omitted interval i can change
independently, two possible current vectors differing only at i are
indistinguishable to the shortcut. Since the old equality path has to
notice this difference and reconsider A, equality alone cannot establish
a hit. Some differences would also change A's verdict, for example a
bystander nonresident extent acquiring a forbidden alias. Even if a
changed byte would happen to leave A's verdict unchanged, it is not an
exact equality witness.

The existing comparator reads through the coherent mounted bdev view.
It is **not** a consistent snapshot against unsupported concurrent
out-of-band raw writes or a scan of all physical media every fsync.
We cannot quietly weaken even its current guarantees. A new authority
must cover that same coherent view, not only what reached a lower disk
queue, and must preserve storage read-error handling for omitted inputs.
A provider which merely promises no intentional overwrites cannot prove
that a formerly readable cold block remains readable now.

## 2. A real exclusion primitive exists, but is narrower

Reviewed matching Linux **v7.3.8** sources, not a generic POSIX assumption:

| Mechanism | What it actually covers | Why it is not this certificate |
|---|---|---|
| `get_tree_bdev()`, block holder, `BLK_OPEN_EXCL` | `setup_bdev_super()` takes an exclusive holder for the superblock. Competing claims are checked by the block core. | This is mutual exclusion against other claimants, not all write I/O. Multiple references to the same active superblock may exist. |
| `BLK_OPEN_RESTRICT_WRITES` | `sb_open_mode()` requests it. When enabled in the block core, `bdev_may_open()` enforces the `bd_writers` count under `disk->open_mutex`: existing write opens conflict with a restricting open, and new ordinary write opens conflict with an active restriction. | `bdev_allow_write_mounted` starts from `CONFIG_BLK_DEV_WRITE_MOUNTED` (upstream default y) and can be overridden at boot. In permissive mode accounting/checking is bypassed. `FMODE_WRITE_RESTRICTED` alone reflects the requested flag, not proof it was enforced. The count belongs to a particular bdev, not every path to the physical bytes. |
| Open restriction + whole disk only | A verified held restriction on a controlled device can exclude ordinary raw writer FDs on that device. | Partition/parent/stacked mappings and direct kernel I/O need separate exclusion. In particular `blkdev_get_part()` gets the whole device and open accounting occurs for the selected bdev; claims and writer counts are different. The upstream Kconfig explicitly excludes lower layer and direct hardware-command access from its protection. |
| `blk_holder_ops` and VFS hooks | Device removal, synchronization, freeze and thaw get propagated. Actual `fs_bdev_mark_dead()` may invoke filesystem shutdown. | No callback on every native byte mutation, nor a generation of all user-visible data. Freeze stops participating filesystem operations; it is not a permanent guarantee against raw writers. Typed Road currently refuses freeze. |
| `diskseq`, disk identity, queue limits, geometry | Useful for identity and invalidation on known life-cycle/geometry changes. | Not a monotonically increasing content version. The current generation cannot distinguish two writes of equal length or a host change at the same identity. |
| Raw-device buffer/folio coherency | The #69 locks/ref lifetime check ensures a current indexed eligible folio/BH may be compared, with scalar fallback. | Uptodate/clean and the folio identity are not a content generation; raw buffered modifications can change the coherent cache even before a lower write. A saved ref, a dirty bit, or a cache-miss callback cannot prove absence of changes. |
| `submit_bio()`, I/O tracepoints and diskstats | Observe parts of the submission/completion or accounting path. | Not an ownership claim. A BIO carries the device and ranges, not the superblock's exclusive-open token. Buffered writes can precede submission, stacked paths and passthrough differ, trace collection may lose events, and host writes do not traverse guest BIO. A counter sampled before/after admission also has a race. |

Source references (symbol names above, links to exact versions):

* [Linux block open and holder logic](https://github.com/gregkh/linux/blob/v7.3.8/block/bdev.c)
* [Linux block mode and holder callbacks](https://github.com/gregkh/linux/blob/v7.3.8/include/linux/blkdev.h)
* [Linux block config](https://github.com/gregkh/linux/blob/v7.3.8/block/Kconfig)
* [Linux VFS superblock setup/removal](https://github.com/gregkh/linux/blob/v7.3.8/fs/super.c)
* [Linux raw file operations](https://github.com/gregkh/linux/blob/v7.3.8/block/fops.c)
* [Linux block ioctl dispatch](https://github.com/gregkh/linux/blob/v7.3.8/block/ioctl.c)
* [Linux BIO submit paths](https://github.com/gregkh/linux/blob/v7.3.8/block/blk-core.c)
* [Linux disk sequence](https://github.com/gregkh/linux/blob/v7.3.8/block/genhd.c)

The measured runner `research/ownership-swap/guest_swap_gate.py::runvm`
creates a fresh VM with the synthetic regular image on virtio-blk,
`format=raw,cache=none`, and the ordinary initramfs. Its command line
does not request write-mount restriction. The prior measurements did
not record the effective `bd_writers` policy. Do not infer the effective
Arch binary setting from the upstream default. Even if confirmed
restricting, it would not fix the remaining gaps.

## 3. Writer inventory and authority boundary

The lease must be held from the coherent initial audit through the last
admission, DATA and D publication, prior/current HOME checkpoint, worker
completion and clean release. It must not depend on periodic polling.

| Writer/source | Handling required for exactness |
|---|---|
| Registered Road buffered file write | Restrict to pinned target inode, approved fixed layout and validated data origin ranges. The immutable captured source folios and existing epoch/mount lock remain. |
| Road metadata/checkpoint/cleanup | In this profile HOME writes are the fixed `swap_group_at` groups, guard writes the primary/mirror, and native decisions/checkpoints/WAL live in the registered control stream. Those writes cannot be globally ignored: keep actual exact HOME/guard/decision checks. Enumerate and check **physical ranges** at all cache mutation and BIO paths, incl. mount setup, close, `typed_worker`, every fallback and queued write. No generic namespace, resizing, repair, alternative redo mode or independent metadata update. |
| Future Road namespace, MFT/bitmap allocate/free, extension/relocation, timestamp/index/security update | Cannot inherit fixed-profile permission. Require explicit proof of touched records and bitmap/runs, and independent validation of exact new bytes including overlap/owner effects. Until proved, invalidate and fall back to full current capture before admitting a dependent transaction. MFT mapping changes require a newly resolved and complete coverage set. |
| Same bdev raw buffered/direct/mmap/write-zero/discard etc. | Mandatory verified write-open restriction plus an enforcement layer covering cache modifications, pre-existing writable references/dirty/in-flight pages and every mutating command. A raw write accepted into the kernel's page cache has already changed the canonical view even if backend would later reject it. |
| Companion mount, loop/DM/root disk/partition aliases, swap, repair tools, privileged passthrough | Exclude all overlapping writers or bring all of them under the same authoritative gate. A check of mounts, FDs, or holders is not an enforceable ongoing barrier. Repair/offline access must be after release; new acquire always full-audits again. |
| Another VM/process/host file writer, QMP block jobs, snapshot/rebase/resize/replace, backing storage management | The storage-side owner must prevent or coordinate all these paths before establishing the lease. A QEMU lock coordinates lock-aware participants, not arbitrary POSIX writers. Fresh path, permissions, a quiet runner and a later exact image oracle are good lab hygiene but not live mutation authority. |
| Media/memory integrity loss, unreadable blocks, transport faults, unreported reset/rebind, inconsistent generation | Ordinary storage read errors must still be detected or an authoritative provider must guarantee readability of omitted bytes while held. If that promise is lost, invalidate before any further admission or writes. A successful old read or a valid checksum cannot prove future readable bytes. Trusted kernel memory is an explicit assumption, as for the original implementation. |

For a real claim also cover writes initiated at setup/teardown and asynchronous
callbacks, and block operations besides WRITE. A source `grep`/unit test is
not the enforcement mechanism. The file write mutex is not a lock taken
by native repair tools, the host or arbitrary BIO producers.

### Other genuine mechanisms / prior art

* [Persistent Reservations](https://docs.kernel.org/block/pr.html) can
  restrict other storage initiators on supporting hardware. They are at the
  initiator boundary, not the filesystem instance; they do not track
  same-initiator raw writes or the cache. Unsupported here and not part of
  this experiment.
* [dm-era](https://docs.kernel.org/admin-guide/device-mapper/era.html)
  already records changed regions per era on a specific mapped path.
  It is useful prior art for incremental invalidation. It needs its own
  metadata and synchronized era snapshots. It cannot cover writes below
  that mapping or dirty native cache bytes above it, and does not grant
  a Road mount a range lease. It also introduces metadata work itself.
* [QEMU dirty bitmaps](https://www.qemu.org/docs/master/interop/bitmaps.html)
  track regions written through the selected block node; [image locking](https://www.qemu.org/docs/master/system/images.html)
  excludes conflicting cooperating QEMU users. Neither provides a
  guest-visible synchronized proof of no mutation on all paths.
* [Virtio-blk Linux driver](https://github.com/gregkh/linux/blob/v7.3.8/drivers/block/virtio_blk.c),
  [virtio-blk UAPI](https://github.com/gregkh/linux/blob/v7.3.8/include/uapi/linux/virtio_blk.h),
  [Virtio specification](https://docs.oasis-open.org/virtio/virtio/v1.3/virtio-v1.3.html):
  ordinary I/O, config changes and cache/flush features are not content
  change generations or immutable per-range claims. No negotiated lease
  interface was identified. A module option, disk name, serial, profile
  cookie, dirty bitmap set by the benchmark, or zero writes in diskstats
  cannot manufacture one.
* Hash trees, CRCs, authentication/integrity tags, sampling and periodic
  sweeps can yield different corruption-detection policies. They do not
  produce an exact byte equality proof for uninspected live input
  without an authority that also covers modifications to the tree.
  Unobserved latent read/medium errors remain separate.

These are prior ideas for pieces of the mechanism, not a claim of novelty.

## 4. Conditional theorem: what would actually make a shortcut sound?

Require an authority object, not a boolean mount option. Let G be a
non-reusable grant identity bound to the exact device/view incarnation,
full covered interval set, owner, life cycle, and explicit guarantees.
Acquire the grant before any certified read and hold it through the
complete dependent publication.

Either an immutable range grant supplies `unchanged(I)`, or a tracked
grant supplies a conservative set T of every interval whose *coherent
observable bytes or readability guarantee may have changed* since the
exact certificate. Missing events are fatal: outside T the provider
guarantees byte equality and coherent readable view. The provider gates
every possible mutation before it can become visible; the grant cannot
be revoked/reconfigured/replaced behind the consumer's back.

A hit is permissible only if:

1. Same grant G, no discontinuity, stable identity, coverage, lifetime,
   geometry and serialization barrier through publication.
2. All canonical substitutions and context K are rebuilt/compared exactly,
   dependent locator changes handled, and all mandatory live HOME, guard,
   checkpoint, future parser, physical destination and bitmap tests remain.
3. Every canonical input not covered by the unchanged guarantee, including
   every one in T, is read/coherently checked exactly to its full required
   byte length (incl. final partial group). No digest and no skipping a
   read error. The simplest tracked implementation falls back to a
   complete current capture/audit on **any** input difference.
4. Either all resulting X equals V (hence deterministic A(X)=A(V)), or
   full current A(X) succeeds and only then a new exact V is published.
   A known unchanged complement gives a valid induction step. Without it,
   a current read/compare is required for every omitted interval.

For the immutable fixed-profile version, the important partition is:
all native MFT physical groups used as live input (unsubstituted),
including records 0/6 and final partial group, are outside the allowed
physical write set. The actual origin groups, guard/mirror, target/reserve
DATA and control storage remain mutable exactly as proved. Gate all
writes by full physical ranges, never merely by logical inode id; a
mixed 4 KiB group must be conservatively treated as mutable unless the
complete canonical substitution proof covers it. The two bitmap streams
can initially be kept as ordinary live compares: their small input cost
does not justify skipping them. The real current substituted physical
groups are checked at the original call sites. `census_group()` coverage
and exact key/length/locators must agree; the original complete audit
must establish any certificate, not a host list of permitted sectors.

### State/lifetime and failure semantics

`ABSENT -> ACQUIRING -> CERTIFIED -> REVOKING -> ABSENT`, with a sticky
`FAILED` for unexpected loss/error. No state persists across mounts.
Authority acquisition and initial snapshot occur before the first
mutation/admission: establish a quiescent coherent view, drain prior valid
I/O, derive intervals, and restrict writes before making the initial
certificate visible. Any transition from whole-view quiescence to a
range grant must be atomic.

A mutation gate has to order mark/revoke **before** a visible write (even
a buffered cache write), then wait until all readers holding the related
transaction grant release it, or serialize approved writer activity.
Holding only `write_lock` or polling a generation at the end cannot
prevent a mutation after check and before D publication. External
invalidation must not need a mutex held by a transaction waiting for
that same I/O. Design the acquisition/lifetime lock ordering with async
completion and VFS folio locks in mind; do not hold a spinlock over I/O.

For a tracked alternative, generations belong to a uniquely issued
incarnation and cannot wrap/reuse; record dirty intervals before first
visibility, not after request completion. Splits, coalescing, partial
writes, failed/unknown writes, zero/discard, mapping changes, cache
invalidations and pending/uncompleted I/O all conservatively widen the
set or invalidate the grant. Multiple changes including change-back
cannot clear a dirty mark before successful exact revalidation. A lost
counter/sample, uncertain event, resource exhaustion or unexpected
writer must prevent the fast hit. Update generations only after
successful required proof; never persist the certificate or treat a
CRC as the certificate.

Before losing authority normally, block new admissions, wait for
dependent writes/checkpoints and all references, invalidate saved
certificate, release only then. On unexpected loss or storage error,
prevent further writes/ACK through the existing write-fail latch and
propagate error, do not claim clean recovery or retroactive undo.
If a coherent ordinary mode is independently re-established before any
dependent write, recapture and perform the existing full validation;
otherwise refuse/remount. No silent downgrade of an acknowledged
persistence contract, and no reuse of OPEN recovery in WSCLEAN1. Events
such as reconfigure, media change, shutdown, remount, freeze/thaw,
offline repair, mapper change, backend reopen or unknown write invalidate
rather than make a saved snapshot current again.

This theorem is strictly conditional. It does not prove a stock block
stack implements these guarantees. A true lease isn't a substitute for
the separately required atomic U nor a claim about physical crashes.

## 5. Concrete next provider, not a fake capability

There is a possible purpose-built, **synthetic-only** implementation if
a controlled backend can provide the grant above. Start by constructing a
private regular-file image and authoritative isolated byte store, with
immutable protected ranges (for example a separately sealed immutable
in-memory source of the required bytes) and private mutable ranges. A
trusted read/write gateway is the only publisher of the mutable view:
reject unapproved overlapping operations before mutation, including
partial overlap, full-block rounding and zero/discard. The host cannot
replace/reopen/rebase or expose a second writable path while held. A
separate export after ordinary close yields a native NTFS regular image
for independent stock readback; never use a real device.

The guest side must *also* enforce the canonical-view mutation boundary
before any block cache update. Require the whole unpartitioned private
device, real effective write-open restriction held over the lifetime,
no aliases or passthrough, and controlled kernel mutation entry points.
A host-only gateway or QEMU filter sees only submitted I/O, so is
insufficient for a dirty guest buffer. A guest-only module cannot check
host storage authority. Create an explicit provider-to-guest grant/hold
interface, bind it to the actual live block view/intervals and make the
provider gate depend on the held grant. Use a fresh full audit after
establishing the interface; no input skip when any grant guarantee is
unknown. The provider must guarantee omitted bytes are coherently
accessible, not simply that it recorded no writes. Trusted memory,
kernel, host/provider and their boundaries are the explicit synthetic
scope. It cannot be generalized to raw disks from a successful clean
run.

If coded, stage a separate experimental module, never enable a new mode
on a generic mount. Tests should use ordinary clean generated images
only: #69 full live compare control vs provider candidate vs full
shadow (whole old comparator still runs on each candidate hit). Include
sparse and dense, exact live coverage/range counts, allocation/identity
proof counters, same native whole-image oracle/readback/reopen and
paired elapsed/CPU/actual bytes and flushes. Control and candidate
must use the same provider/transport; stock should also use the same
transport with appropriate ordinary permissions if possible.
Report any transport difference separately, not as a comparable
improvement. Record whether the provider really enforces its checked
contracts, rather than treating a passing clean shadow as proof
against other writers. No intentional faults, interrupted writes,
raw-mounted mutations or real devices in this scope.

**Current decision: blocked at the grant, before implementation.**
The existing distro QEMU virtio raw path has neither the coupled
guest/host mutation authority interface nor a read-stability guarantee
for omitted native blocks. We have no complete, verifiable enforcement
point. Switching a module parameter to skip census would test a guess,
not this theorem. Retain all #69 code and gates unchanged; do not add a
timer/generation shortcut. A purpose-built provider is a separate
engineering project, not a one-line mount option or a physical-device
qualification. No additional performance or recovery experiment was
run for this design-only step.

## 6. Performance ceiling and priority

The previous #69 paired medians:

| Fixture | Compared canonical bytes / fsync | #69 census time | #69 warm wall | Stock warm wall | Illustrative warm wall minus entire census |
|---|---:|---:|---:|---:|---:|
| sparse | 87,050 | 8.98 ms | 247.73 ms | 163.28 ms | 238.75 ms |
| dense | 1,135,754 | 56.13 ms | 307.80 ms | 165.92 ms | 251.67 ms |

The last column is subtraction of independent medians, **not measured
savings, a formal latency bound, or a forecast**. Even pretending the
whole census had zero cost leaves around 1.46x/1.52x stock in that
simple arithmetic. In reality some exact validation must remain, and
the provider has overhead. The dense asymptotic improvement is useful
for large metadata sets but cannot by itself close the write-performance
gap in the present workload. Prioritize a matched profile of remaining
checkpoint, native mapping/expected FILE construction and submission
costs; investigate removal of duplicated deterministic work or genuinely
independent I/O waits with unchanged validation/order before choosing
an invasive storage provider. Do not trade precise recovery for a
benchmark. Strict redo and optional Witness-S with actual U remain
separate contracts; neither receives a silent change to native
validation.
