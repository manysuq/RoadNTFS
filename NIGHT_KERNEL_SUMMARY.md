# Independent NTFS kernel prototype checkpoint

Local branch `index-unlink-large58`, checkout
`~/projects/rust-ntfs-kernel-indexunlinklarge`. It is independent of the
coordinating main/other developers' unfinished branches. Exact combined
base **53e9294**. Functional HEAD before the final test/benchmark-only
commit: **1d77e0b**. No push, pull request, host module load, host mount,
sudo, real block-device access, user Data modification or system settings.
All writes and power-cut/recovery experiments were inside QEMU with
private, disposable regular-file images; original source images were
verified unchanged. All new code remains explicitly experimental.

## Included functional commits after combined base 53e9294

| Commit | Scope |
|---|---|
| `d93a280` | KIND43 closed last-link deletion of 1–2 initialized mapped clusters in an existing allocated I30 leaf; exact stock POSIX EA recognition for whole-FILE retirement only |
| `2bb4aa6` | KIND46 single bounded atomic 1–4 → 5–12-cluster growth; physical prefix preserved, contiguous free suffix, one native bitmap block |
| `986d589` | KIND47/48 larger mapping same-count positive resize/append, exact tail release or full zero truncate back to empty resident |
| `d436ec8` | KIND55 direct resident → 2–12 clusters; KIND56 bounded 5–11 → 12 extension; ordinary new-file/pwrite/ftruncate/O_APPEND, validated old physical map |
| `3aa7949` | Explicit opt-in `experimental_batch_alloc` ordered metadata payload/target I/O within unchanged durable barriers (only selected allocation kinds) |
| `f0dd109` | Group strict monotonic MFT audit reads by logical four-record physical block; exact per-record old-overlay, USA and ownership equivalence |
| `760c2ab` | local KIND57 atomic ordinary resident-I30-parent closed nonresident last-link unlink for 4–11 clusters, correct native MFT/volume bitmap release, stack-bounded recovery |
| `1d77e0b` | local KIND58 analogous larger closed unlink from one existing ordinary allocated I30 leaf, strict no-balancing/no-separator scope |

Combined base 53e9294 already contains the earlier integrated small
allocation, one-cluster grow/free, 1→2/2→4 growth, small-map same-count
resize, 2–4 cluster tail/zero release, ordinary 1–3-cluster unlink,
legacy resident namespace/index work, read extensions and global ownership
proof. Original smaller standalone commits and the diagnostic profiling
branches are preserved separately; not all original hashes are ancestors
because their functionality was integrated/cherry-picked. The separate
FUSE project remains independent and is not part of this kernel checkout.
KIND57/KIND58 are **local IDs**, not globally reserved; reconcile conflicts
and source/API changes before any future integration. The coordinating
branch's later changes have not been merged here.

## Verified highlights and limitations

- Kbuild for Arch Linux `7.3.8-arch1-1`, **113 checked-overflow Rust models
  passed (2 prior ignored)** in latest functional branch. Actual legacy
  kind43 full small-file suite, valid 256 MiB cross-bitmap refusal suite,
  and local kind57 ordinary large smoke re-run on latest branch, exit 0.
- KIND57: actual 4/5/8/11 source cluster counts, native stock EA, actual
  fragmented source; 20 actual transaction stage cuts +2 PREPARED failures,
  two interrupted undo and two mixed-sector cases; 37 corrupt/forged
  images refused before writes. Valid n12 and multi-bitmap sources refused
  EOPNOTSUPP full-SHA unchanged. Earlier first guest rollback stack panic
  fixed and independently reverified from the preserved pending image.
- KIND58: actual stock-native 3/8/11 cluster files, including real
  fragmented physical mapping with backward final LCN; 18 actual stage
  cuts +2 PREPARED failures, two repeated undo, two mixed-sector cases,
  48 malformed cases rejected SHA-identically. Valid 12-cluster cap,
  internal separator and valid multi-bitmap n11 all mount and refuse the
  operation safely. Whole image outside the journal compared exactly to
  independently reconstructed old or committed picture, plus native
  stock remount, exact sizes, contents and bitmap/free-count proofs.
- Prior equal full initialized 45,389-byte pwrite + `O_DSYNC`/`fsync`/
  `syncfs` benchmark: 6 samples/mode, original serial median 51.351 ms,
  batched 47.566 ms, native ntfs3 18.866 ms. Same physical initialized
  size on all samples. Batch reduced median counted write requests
  62→22 (same 416 sectors/10 flushes), not barriers. Later read grouping
  reduces diagnostic logical read calls 2641→922 (65.1%), while paired
  full-write elapsed median 48.665→47.535 ms with shared ~388 ms outliers;
  latency data noisy and full exact proof unchanged. See `ALLOC_BATCH.md`,
  `AUDIT_GROUP.md` and the saved CSV/logs.
- Narrow experimental allocation paths support up to 12 **4 KiB**
  clusters (48 KiB), ordinary closed unlink up to 11 (44 KiB), one native
  bitmap block. Allocation geometry deliberately caps volume at ~4 GiB
  (1,048,576 clusters) and plain 1 KiB FILE records; bounded MFT/no attr
  lists. This is **not** a general write-capable replacement for kernel
  ntfs3 or ntfs-3g, and cannot be deployed on the user's actual Data.
  Unsupported larger/complex operations refuse rather than guess.
- Custom private undo journal, exact old/new pictures, maximum 16-block
  metadata mutation plan; 128 KiB old/new heap workspace. Not native
  NTFS `$LogFile`; no assertion of Windows recovery interoperability,
  power-loss support beyond verified synthetic configurations, full
  filesystem repair, general sparse/compressed/ADS/multilink mutation,
  or secure erase. Native reader checks were only after clean/recovered
  state. Explicit experimental write mode only; RO default preserved.
- Strong evidence for intended bounded case is not production readiness.
  These changes remain local until a deliberate review/integration with
  all other independent branches. Real user files and actual devices
  were never used in validation.

Detailed stage docs, `results/*.txt`/CSV, exact guest runners and model
suite are checked into this branch; local `tmp/` logs capture actual VM
serial outputs and guarded fixture runs.

## Final apples-to-apples guest durable unlink benchmark

36/36 verified samples, same 64 MiB synthetic native seed, same guest
warmup and `unlink+syncfs`, six randomized samples per size/writer:

| Source clusters | Rust serial private journal, median | Stock kernel ntfs3, median | Rust slower |
|---:|---:|---:|---:|
| 3 | 48.444 ms | 6.614 ms | 7.32× |
| 8 | 54.344 ms | 6.786 ms | 8.01× |
| 11 fragmented | 56.903 ms | 6.631 ms | 8.58× |

Rust 35/45/51 write requests, 200/280/328 sectors, 10 flushes; native
10 writes, 72 sectors and 1 flush for each size. Both had successful
native remount, exact allocation delta and independent raw/user-visible
checks on every trial. Strong evidence for current performance cost,
not a claim that journaling models are interchangeable. Full methodology,
ranges, raw CSV and limitations in `INDEX_UNLINK_BENCH.md`. No subsequent
algorithm change; this final commit contains benchmark/test/docs only.
