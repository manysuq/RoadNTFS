# Direct Standard: live read-only capture gate

This is a distinct, physically read-only laboratory module, staged from
#74 with the old enrollment, native initial home, empty-log, exact
control and full origin census still required. #82's supplemental
complete named-owner proof now receives actual current kernel reads.
The module has no admitted write path: physical device must be RO,
superblock RO, file modes 0444, writable open explicitly refused, typed
writer never initialized, borrowed DATA sink explicitly returns EROFS,
all original metadata write sinks remain disabled. Main and existing
modes are unchanged.

The independent host parser generates a bounded canonical seed bundle
and a distinct 32-byte initramfs expected pin, never selected from
disk at mount. C loads them only at module init and verifies the actual
bundle using kernel SHA256, then Rust validates canonical framing and
the #82 pin via actual kernel SHA256. The expected owner identity also
comes from the original trusted RTL5 grant plus the current native
root sequence. Full initial MFT, bitmaps, all actual root INDX pages,
UpCase, log, mirror and controls are captured anew. The current boot
and primary FILE0 are checked before using its pinned mapped extents;
all stream-owner FILE records are freshly checked before using further
maps. External I30 only: root FILE5 must remain exactly immutable.
No arbitrary physical offset from the seed bypasses an exact owner
check. Data/reserve allocations remain in the full census, with all
bystander named roles protected.

The mount serializer covers old admission and new capture. Each
successful sb_bread retains a BH reference; Linux buffer_head.h
documents that nonzero reference prevents buffer detachment. Explicit
folio reference, folio lock then BH lock; recheck current bd_mapping,
index, exact folio/BH size, single mapped buffer identity, clean,
uptodate and no writeback/error before copying bytes. Release both
locks and refs on all exits. The Rust FFI workspace is private,
26,816 bytes, allocated off stack; Block descriptors borrow only
the two separate bounded bundle allocations within the synchronous
call, no references escape. Actual module disassembly shows the
FFI own stack allocation 1480 B, live BH reader 32 B, direct mount
capture 280 B, authority audit 600 B, parent walk 3656 B (excluding
pushes and nested call frames); these are measured own frames,
not a blanket maximum stack proof. Physical virtio RO eliminates
external writes for the ordinary cohort tests, not for future RW
operation. It is not a writable-device authority lease.

## First compiled and run checkpoint

Actual official distro Linux 7.3.8-arch1-1 headers/modules,
Rust 1.100.1, GCC 14.2 host build, QEMU 10.0.13 TCG. Stage from
commit 3d1f02b; module SHA256 ebd70db1461e45b4b26e9e15cbb39440d806b46347e209ba4fa6c4559dc03c1d.
Sparse and dense, two independent ordinary RO mount/unmount cycles
each, exact independent canonical digest match and all protected
owner counters match. 4 mounts / 64 MiB direct target native reads,
zero disk written sectors and flushes; independent stock ntfs3 RO
reopen of each whole 128 MiB regular file, target and reserve byte
exact, and complete raw image unchanged. See preliminary-results.json.

| profile | bundle bytes | initialized/allocated FILE | protected spans | I30 pages/keys | capture cold/warm ms |
|---|---:|---:|---:|---:|---:|
| sparse | 2,475,806 | 77/32 | 13 | 1/25 | 238.25 / 106.46 |
| dense | 3,734,630 | 1101/1056 | 14 | 52/1049 | 202.75 / 183.91 |

These times cover initial pin validation and full new capture+audit (not
a write or fsync benchmark). The naive full copied/hash/decode capture
is not competitive to run in every ordinary fsync. No crash qualification.


## Final strengthened build

Commit edc4486; module SHA256
7e82c2cdd03fb8727fcb00d591d86829958fc1fb8355093941b71f01134205d9.
Final gate additionally compares *every byte* of the newly captured
initial bundle with the trusted seed, not just its SHA. Two new pure
canonical framing/complete visible-run tests plus prior #80/#81/#82
regressions: 12/12 passed, including every 65,534 eligible USA tag.
Repeated fresh sparse and dense synthetic images. 4 further actual
ordinary RO guest mount/unmount cycles and 2 independent native stock
reopens. Complete exact current bytes, independently enumerated named
owner census and all native DATA bytes, zero guest written sectors and
flushes, both full 128 MiB postimages unchanged. Final raw numeric
results and source hashes are in results.json/tested-sources.json.

| profile | capture cold/warm ms | full mount cold/warm ms |
|---|---:|---:|
| sparse | 128.26 / 109.74 | 193.21 / 143.23 |
| dense | 193.67 / 167.99 | 327.47 / 240.22 |

The read-only gate's physical exclusion is a deliberate stronger
prerequisite, not a demonstration of writable-device coherence, durable
metadata update or clean-close/reopen after mutation. No pwrite/fsync
benchmark is claimed. Lock ordering was inspected in this kernel build;
the ordinary runs are not an exhaustive lockdep or adversarial test.

## Remaining concrete writable integration gate

1. **Don't repeat this full capture every batch.** On successful
   initial admission, preserve an exact validated current cohort and
   native read plan in private mount state. On *each* future write
   admission, compare every currently owned MFT/bitmap/upcase/log/
   control/index/guard byte via the grouped coherent native comparison
   (bounded references, complete range checks, no stale cached
   certificate). Fail closed on any mismatch. Because equality is
   exact to the entire previously validated input and mappings, there
   is no need to rehash/copy/decode every unchanged page. Measure the
   actual 64 repeated compares before enabling the writer, including
   the 2 MiB log; do not silently omit it or infer unchanged contents
   from dirty bits. The initial full capture remains the authority.
2. **Old enrollment and home checks must evolve together.**
   en_native_bind/standard_home currently demand initial raw clean
   guards and initial target FILEs. Correct changed clean guard USA
   and SI/FILENAME/I30 must not be rejected on clean reopen, but it
   is not safe to just remove those checks. For the new mode alone,
   keep enrollment SHA & exact controls and original native origin
   binding; delay initial raw home equality to full #82 current
   admission with dirty=false; only then use the independently
   validated canonical group substitutions of the original #74
   ownership check. On later dirty admission current guard/FILE/I30
   must be fully checked first. Reject dirty or nonempty log on
   ordinary entry. Existing modes untouched.
3. **A precise predecessor/successor plan:** use #82 off-stack
   CandidateSlots/GuardWorkspace, derive physical MFT groups from
   validated current FILE0 and selected external I30 mapping, require
   exact independent #74 target/reserve and native extent consistency.
   Construct at most target FILE group, selected single INDX group,
   or matching primary+mirror guard pair. All previous byte images
   are from current live proof, never stale initial USA. Build all
   candidates and validate bounds before DATA submission. One private
   sink rechecks each exact predecessor under actual BH lock; refuse
   anything outside the prepared cohort or wrong lifecycle. No generic
   raw metadata write primitive becomes enabled.
4. **Writable cohort authority and dirty lifetime:** test only a
   separately opted-in trusted synthetic QEMU guest with exclusive
   workload and no other raw writer, acknowledge this limitation
   explicitly; mount alone is not a raw write exclusion mechanism
   (#70). The old read-only check must not be relaxed into ordinary
   device support. Before first DATA mutation, exact current guard
   pair -> fresh matching dirty group, wait both completions and
   checked device flush, verify actual. Keep dirty for mount lifetime.
   Restore per-folio last-ranked timestamps to avoid older WB
   regressing SI. For each admitted DATA batch: complete DATA,
   exact current native SI/FN+selected INDX writes, wait all and
   checked flush before ACK, verify actual successor bytes before
   advancing the expected cohort. Latch on every error and refuse
   further writes. Do not clear dirty on an error. Reobserve entire
   expected cohort on each subsequent admission.
5. On ordinary quiescent close only (VFS exclusive shutdown,
   sync_filesystem complete, no write_failed or dirty pending DATA),
   exact current mirror/primary dirty -> fresh native clean USA,
   checked waits+flush+exact readback. A later mount must accept only
   the admitted clean native shapes with external pin and empty
   native log. No native LogFile writes, no WAL promise, no claim of
   old-or-new unacknowledged DATA or metadata atomicity. Any unclean
   volume may require native repair. Then perform the matched
   same-effect stock workload (DATA + SI + FILE_NAME/I30), independent
   whole native postimages, checked fsync and clean reopen. This
   milestone cannot be claimed from the RO proof above.

No writable sink is enabled in #83: that is an intentional boundary
until the current-vs-predicted exact transport and new lifecycle are
implemented and validated together, not a fallback to frozen metadata
or unverified journaling.

