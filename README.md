# rustntfs — experimental in-kernel Rust NTFS reader

A real Linux filesystem module, **read-only by default**, with a separate
opt-in overwrite-only experiment. Not FUSE and not a replacement
for the production ntfs3 driver. Built and tested on Arch Linux,
kernel 7.3.8-arch1-1, Rust 1.100.1, GCC 16.2.1, x86-64.
The test workflow never loads this module into the host kernel.

## Design

- `parser.rs`: no_std Rust for NTFS 3.1 volume geometry, MFT records, USA
  fixups, attribute parsing, nonresident runlists, resident data, sparse
  extents, explicit initialization boundaries and volume-provided Unicode
  `$UpCase` case folding. Checked offsets and fixed upper bounds; no
  dynamic Rust allocations or panicking index operations in the kernel.
- Real `$I30` directory root/index-allocation/bitmap traversal. Indexed
  lookup follows matching ranges, including adjacent equal folded
  separators, then checks the target MFT sequence and live FILE_NAME.
  Read-only VFS directory iteration uses resumable offsets.
- `vfs.c`: external module glue for superblocks, dentries, inodes,
  folios, mmap, and block I/O. Data mapping parsed once per open inode;
  Linux page cache and batched aligned read BIOs (up to 128 KiB), with
  a checked smaller-read fallback. The parser/VFS boundary uses narrow
  synchronous FFI. Requires the matching Linux headers with Rust enabled.
- RW requires the explicit experimental_overwrite mount flag. The normal
  path is read-only. Reconfigure cannot toggle mode; dirty volumes are refused.
  No creation, truncation, renaming or deletion.
- On the experimental path, the Rust verifier proves a plain fully
  initialized nonresident file's physical mapping, checks every active
  MFT record for crosslinks and verifies NTFS allocation bitmap bits.
  Writes are through synchronous block buffers with a flush per syscall;
  Linux clean pagecache mappings are invalidated before the write.

## Build and test

On the tested Arch environment (shell as normal user, **no sudo**), from
this checkout:

```sh
make -j2
RNTFS_CPUSET=0-3 make test
RNTFS_CPUSET=0-3 make bench
RNTFS_CPUSET=0-3 make rw-test
```

Omit `RNTFS_CPUSET` if pinning is not wanted. Prerequisites: matching
kernel image/headers (CONFIG_RUST=y, CONFIG_MODULES=y), matching system
`/usr/bin/rustc`, GCC, binutils, Python 3, QEMU, cpio, gzip, mkntfs/ntfscp
(ntfs-3g tools), stock ntfs3 module, and coreutils. On other distributions,
set `RNTFS_KERNEL_IMAGE` to the image matching the running kernel and
ensure virtio-blk/devtmpfs support is built into that image. Not tested on
other kernel versions or architectures.

Tests generate new **regular files** under this checkout's ignored
`images/` directory, using mkntfs/ntfscp and the independent stock ntfs3
driver in a disposable QEMU guest. The stock native driver creates the seed. The overwrite and fault
tests write only fresh temporary regular-file clones; originals and
unsupported-write clones are independently checksummed. The guest runs
with no networking, no host shares, no PCI pass-through, no host block
devices. All RO test/benchmark drives are readonly and checksummed before/after.
Writable clones live in private temporary guest directories and the entire
Rust-written image is checked byte-for-byte against an independently
computed expected image. The wrapper rejects root,
symlinked directories and non-private/non-regular image paths. Logs
are saved to ignored `tmp/`. Run in a fresh checkout if partial fixture
creation failed; never substitute a real partition. **Do not insmod or
mount this experimental module on the host.**

The compressed synthetic true-sparse fixture in `tests/fixtures/` is
independent of user data and prior checkouts. Its 32 MiB NTFS volume
contains a 4 MiB sparse.bin with four allocated 4 KiB clusters separated
by 255-cluster holes. Uncompressed SHA256:
`bc860c693cb558a70a35000a6255454e843f4c65359416c559221dbe6db710c7`.

## Verified result

Fresh source-only reproduction, 2026-12-25:

- Real external rust_ntfs.ko linked via Kbuild and loaded in an isolated
  Linux VM. No kernel panic/warning during successful guest runs.
- Ten Rust parser tests passed with overflow checks enabled, including
  thousands of deterministic malformed metadata/index inputs, true
  sparse holes, fragments, checked USA fixup, all 180 indexed names
  and their uppercase spellings, nested Unicode, corrupted INDX,
  deliberately unallocated bitmap bits and physically crosslinked files.
- Real guest `ls`, `cat`, `sha256sum`, cross-cluster reads and EOF,
  Unicode lookup, refusal of RW mount/create/open-for-write/remount,
  clean unmount and unload. Deliberately damaged boot/MFT USA/runlist
  and dirty volume returned EINVAL/EIO/EIO/EUCLEAN. All SHA256 matched
  expected contents; volume image hashes unchanged.
- Stock ntfs3 and rustntfs both mounted read-only in a second identical
  QEMU environment: identical payload hashes for bench.bin,
  fragment.bin, nested Unicode data, non-ASCII names and sparse.bin.
  Guest checked real sparse-hole zeros and readonly mmap.
- Source-only fresh test and benchmark wrappers both pass.

### Same-guest benchmark against in-tree ntfs3

i5-12400F host, 2 virtual CPUs, 768 MiB QEMU TCG guest, both drivers
loaded in the same VM; identical cloned synthetic volumes, raw cache=none.
Three repeats per driver/workload, alternating order; cold means **guest**
cache dropped, warm means immediate repeat. Not a real hardware/disk
throughput benchmark. Host background load and TCG may influence times.
All sample checksums agree. Median elapsed time, lower is better:

| Workload | rustntfs cold (ms) | ntfs3 cold (ms) | rustntfs warm (ms) | ntfs3 warm (ms) |
|---|---:|---:|---:|---:|
| Sequential read 64 MiB | 224.44 | 79.02 | 20.26 | 20.36 |
| Random aligned 4 KiB × 2,048 | 393.81 | 268.06 | 4.21 | 4.13 |
| List 180-entry directory × 10 | 6.44 | 13.15 | 3.77 | 2.88 |
| stat 180 files | 20.29 | 7.93 | 1.05 | 0.74 |
| Open/read/close 180 small files | 29.50 | 16.94 | 1.74 | 1.49 |

Cold sequential throughput is ~285 MiB/s versus ~810 MiB/s in this VM;
warm sequential is ~3.1 GiB/s on both. Cold metadata and random reads
remain slower except listing this particular directory, where the
prototype avoids reading each file record. Earlier heavily contended
measurements varied substantially; don't generalize the directory or
random-read ratios beyond these workloads.

All 60 measured samples and guest check details are in `results/`.

## Scope and known limitations

This is a proof of concept for supported **clean, plain NTFS 3.1**
volumes. It supports 512-byte logical sectors, power-of-two 512–65536-byte
clusters, up to 4096-byte file/index records, 32 extents per mapping,
up to 65,536 MFT records, up to eight index levels and 8192 index blocks
with resident bitmap. It does not support full attribute-list/extension
records, compressed/encrypted data, directory reparse points, arbitrary
case-sensitive NTFS namespaces, journal replay, complete Windows
security descriptors/ACL, alternate data streams, accurate physical
allocation counts, real file timestamps/ownership, or all legal volume
layouts. Unimplemented formats return errors where recognized.
Directory-only/full-volume consistency is not certified: lookup does
not scrub all unvisited branches. No kernel sanitizers, memory
allocation fault-injection, concurrent filesystem stress suite or Windows chkdsk
verification have been performed. There is no claim of production safety.

## Experimental existing-data overwrite

The opt-in mount option is **experimental_overwrite**. Do not mount real
volumes with it. The only supported write is a synchronous 4 KiB aligned,
4 KiB–128 KiB overwrite of existing initialized allocated data in an
ordinary, uncompressed, unencrypted, non-sparse, nonresident user file,
at most 1 GiB. No append, extend, shrink, resident write, metadata change,
O_DIRECT, shared writable mmap, named stream write, create or delete.
Attribute-list layout on the volume prevents the conservative ownership
audit. Before first write per inode, Rust scans all initialized active
MFT records, including extension records, refuses any attribute list,
checks all physical runs for overlap with the target and checks all
target clusters against the volume allocation bitmap. Writes to boot/
MFT/system data, sparse and unsupported layouts are refused. The audit
is not a full consistency checker.

The write-through C glue takes an inode lock and mount-wide writer mutex,
invalidates affected clean file pages/mappings (pinned pages may cause a
pre-I/O refusal), copies only verified kernel buffers through cached block
heads, waits for completion and issues a device flush. Any I/O/flush failure
latches writes off and reports failure; a completed durable prefix can be
reported as a short write. No NTFS metadata, timestamps or journaling are
changed. The prototype deliberately does *not* guarantee atomic
multi-sector writes or recovery of torn user data after a power loss.

`make rw-test` verifies actual write/read/cache coherence, private mmap,
reopen, refusal cases, sparse protection, fragmented allocation overwrite,
native ntfs3 remount of the Rust-written disk and independently
calculated hashes. The independent Python checker obtains physical
mapping pairs with ntfscluster and actual contents with ntfscat, computes
expected payloads and reconstructs the full expected raw image. In a
fresh reproduction every byte of the 256 MiB Rust image matched,
including unchanged MFT/bitmap/journal. QEMU blkdebug additionally
injects a real device write EIO: write and fsync fail, subsequent writes
are refused, cached read returns original data, and the fault image
hash is unchanged on unmount/unload.

### Experimental overwrite benchmark

Same guest, identical writable seed clones, three alternating repeats,
O_DSYNC on both, explicit fsync after each workload, verified payloads.
Median times (fresh reproduction):

| Workload | rustntfs (ms) | stock ntfs3 (ms) |
|---|---:|---:|
| Sequential 4 MiB (32 × 128 KiB) | 168.58 | 126.44 |
| Random 512 KiB (128 × 4 KiB) | 392.97 | 484.26 |

This is ~23.7 vs ~31.6 MiB/s and ~326 vs ~264 synchronous IOPS. Native
random latency varied a lot (one 1448ms outlier). The Rust prototype
does not update metadata, and does not provide equivalent full NTFS write
semantics. No claim of general performance superiority. See
`results/overwrite-bench.csv`.

The next stage is supporting creation/resize/metadata only after proving
allocation/bitmap and MFT/index updates, NTFS durability ordering,
journaling/recovery semantics, crash injection and independent cross-driver
verification. The current restriction protects data; exposing these
operations before their consistency is proven would be irresponsible.

License: GPL-2.0-only. The Linux kernel and stock ntfs3 are not vendored.
