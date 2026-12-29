# First explicit Standard fixed DATA-only result

**Status: clean synthetic experiment only, not a production feature or crash-recovery qualification.** See [DESIGN.md](DESIGN.md) for the narrow contract and excluded native metadata mutations. The isolated staged FS is `rntfsstdlab`; both module `standard_data_only=1` and mount `standard_data_only` are required, plus the synthetic enrolled virtio profile. No changes to the strict or Witness-S modules or mount defaults.

## Actual kernel execution

Built the staged C/Rust kernel module against Arch Linux 7.3.8.arch1-1 headers using Rust 1.100.1, then booted the distro 7.3.8-arch1-1 kernel and QEMU 10.0.13 TCG. Only generated 128 MiB regular-file NTFS images, 4 KiB clusters, 512-byte logical sectors, independent per-arm image copies. One native target exactly 16 MiB, 8 MiB registered reserve, and sparse or 1,024-bystander dense MFT. The same 64 serial aligned high-entropy 16 KiB writes, each followed by fsync, with revisits and matched alternated run order. Both arms use an explicit host flush of their prepared seed copy before the guest starts. No guest or host fault injection. Full source and module hashes are in [tested-sources.json](tested-sources.json).

- Development smoke: one complete sparse pair. Final matrix: three complete sparse pairs plus three complete dense pairs (**12/12 normal writer runs**).
- All six Standard arms returned 64 successfully completed and flushed ordinary DATA batches, 256 pages, no latched errors or old-page fill reads. Live mtime/ctime and all recorded native SI timestamps, every runlist, entire reserve, bitmap, mirrored guards, empty native log and control bytes are unchanged.
- Exact whole 128 MiB image equality for all six Standard arms against an independent host oracle: only the expected user DATA bytes from the original native mapping pairs are replaced. This covers all metadata and also unmodified DATA. No trace-derived addresses in the oracle.
- All 12 final writer arms independently booted the native distro NTFS3 driver readonly and compared the exact native target and reserve; the host native tools independently verified both files and the bitmap. All six Standard arms then cleanly reopened in the Standard module. Both extra readback/reopen checks leave the image byte-for-byte unchanged. No native driver unclean replay or real disk validation.

## Matched timings

Medians of the three runs per arm. Warm includes all 64 calls/fsyncs and ordinary drain; mount includes file open. The workload is 1 MiB of submitted writes (some logical pages rewritten).

| Cohort / arm | Warm ms | Mount/open ms | Cold ms | Guest warm process CPU ms | Hot fsync median ms (excluding first) | Warm write KiB | Flush |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse Standard | 122.06 | 171.10 | 293.16 | 80.49 | 1.415 | **1024** | **64** |
| Sparse ntfs3 | 117.97 | 39.37 | 156.59 | 45.31 | 1.075 | 1536 | 65 |
| Dense Standard | 197.77 | 244.39 | 442.17 | 141.07 | 2.536 | **1024** | **64** |
| Dense ntfs3 | 122.30 | 41.90 | 164.20 | 51.06 | 1.181 | 1536 | 65 |

Sparse warm Standard is 3.5% slower; dense is 61.7% slower. One sparse trial wins and two lose (Standard range 111.91–153.44 ms, stock 114.79–121.04 ms). Thus there is near parity on this *one narrow sparse workload*, not a universal performance claim. The single checked flush per completed Standard batch and exactly 1 MiB of physical writes are the key structural difference. Stock has additional native SI work; Standard intentionally has no timestamp mutation or general metadata operations. The guarantees and features are not equivalent, and no claim that Standard is a general substitute for stock follows.

Historical #71 Witness clean observations were 249.02/293.96 ms sparse/dense and 1600 KiB /73 flush: different contract and different measurement cohort, **not** a paired improvement claim. Strict and Witness retain their separate protected publication paths.

## What remains

The dense result highlights continuing complete live ownership census overhead. It is not safe to silently reuse stale authority or remove that check; see #70. The initial Standard mount also reads strictly every byte of the empty native log, as well as native enrollment and ownership; median read volume is 2428/3464 KiB vs stock 224/228 KiB (sparse/dense). A future same-contract engineering step could batch coherent exact native-log reads, and reuse the proven bounded exact live-MFT group comparator from #69. Neither may remove live validation. That would address observed work, not turn clean-only tests into crash qualification.

To move beyond this limited DATA-only path, design and implement genuine native NTFS metadata journal transactions for at least SI/size/allocator/index changes, native restart state and redo/undo replay. With those additional mutations, the full metadata consistency + durable fsync contract must be validated independently. Do not equate an omitted DATA WAL with a native metadata logger. The current lab permits only fixed allocated overwrites, freezes timestamps, never modifies native or private log/decision state, and makes no guarantee about exact old/new unacknowledged user DATA. No real-device or crash guarantee.

Raw final data: [sparse-matrix.json](sparse-matrix.json), [dense-matrix.json](dense-matrix.json). Development pair retained separately.
