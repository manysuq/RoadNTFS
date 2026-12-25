# Deferred journal data: actual VM evidence

Explicit optional buffered semantics, not change to strict/default journal mode. Code d82cd35 plus sync-mount/RWF hardening 8fec269; test harness 1eff2df. QEMU TCG 2vCPU/768MiB CPU6–7, identical three synthetic regular-file NTFS clones in same guest, rotating driver order, all timed ordinary pwrite plus final fsync (O_DSYNC workload additionally synchronous per request). 3 independent VM runs ×3 repetitions, no omitted samples; every byte of both custom volumes except reserved journal independently matched expected; native file payload exact by ntfscat; original seeds bitwise unchanged.

All 135 raw latency samples retained. Every run: custom synchronous 2496 durable data transactions, deferred 627 (3.98× fewer). No native data journaling or full-feature parity claimed.

| Workload | sync custom (ms) | deferred custom (ms) | stock ntfs3 (ms) | own sync/deferred |
|---|---:|---:|---:|---:|
| odsync4k64 | 563.804 | 556.228 | 160.051 | 1.01× |
| partial257x128 | 1195.652 | 10.364 | 3.370 | 115.37× |
| random4k128 | 1144.887 | 1140.582 | 8.484 | 1.00× |
| seq4k256 | 2357.314 | 129.448 | 9.446 | 18.21× |
| window-random4k256 | 2520.999 | 131.036 | 8.956 | 19.24× |

Large sequential or window-local request coalescing improves the custom journal dramatically; full-span random and O_DSYNC unchanged within variation. Stock remains substantially faster across these write workloads. Host flush outliers included, medians of nine samples, not physical hardware.

## Actual cut/error/lifetime proof
- 15 mode tests: reject unsupported/no-journal/RO or conflicting shared-superblock mode, abrupt cut before fsync and after close raw entire image unchanged incl generation2, one coalesced generation+2 on read/fsync/syncfs/other-inode drain/unmount, O_DSYNC/RWF_DSYNC gen6, synchronous mount three fully durable writes gen8, final partial-block slack exact, 128KiB window crossing commits previous window only, stage RMW read failure returns synchronously and prior accepted pending window remains intact/commits, four concurrent writers and clean unload.
- Actual blkdebug payload/PREPARED/target/CLEAN write failures at deferred fsync; previous pwrite returned accepted buffered bytes, fsync and syncfs return EIO, reads/writes latched, exact full raw undo and native RO remount after custom recovery. No claims of native journaling.
- Actual abrupt power cut after staged data then each of 8 metadata mutations (create/resident overwrite/extend/ftruncate/rename/unlink/mkdir/rmdir) without read/fsync. Each one data journal and one metadata transaction (generation+5), exact independent full raw MFT/I30/bitmap/USA proof, native RO verified.
- Concurrent 128 data writes, 64 racing whole-block reads (exact old or new), 12 loops resident resize/write/truncate and namespace create/rename/unlink; syncfs, full native file verification, clean unmount and unload, no observed lock inversion. Not a formal lockdep/KASAN proof.
- Final integrated-base 40/40 parser tests, actual RO/malformed refusal, ordinary sync RW/short-write/fault, data journal read/merged-write errors and exact undo, readstress including persistent read/MFT faults, compression suite PASS. No unresolved parser panic symbol. No host loads/real block devices.
