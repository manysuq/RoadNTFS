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

