# Session guard: ordinary native correctness and sparse synchronous-write cost

Private synthetic 128 MiB regular images, QEMU/TCG, the same Arch 7.3.8 kernel and VM configuration with either RoadNTFS or stock ntfs3. Fresh identical-layout copies per trial. Each trial writes two discontiguous 4 KiB pages per fsync, 16 epochs, 32 pwrites, 128 KiB useful DATA. The reported total includes closing and draining the async native checkpoint. It does **not** include boot/mount, and is not end-to-end cold volume or hardware performance.

| Median over three | RoadNTFS | ntfs3 |
|---|---:|---:|
| Write+fsync interval | 152.1 ms | 55.5 ms |
| Including final drain | 181.7 ms | 76.4 ms |
| Guest block writes including drain | 416 KiB | 256 KiB |
| Guest flush requests including drain | 52 | 17 |

Per-pair total-time ratios (Road / ntfs3): 2.04, 2.38, 3.75. **Median pair: 2.38× longer.** The current test does not show speed parity, whole-volume durability, or a hardware speedup. Compared with the previous range gate on the same operation shape (separate benchmark session), Road device writes fell from 960 to 416 KiB (−56.7%) and flushes from 160 to 52 (−67.5%). Timing comparisons across separate sessions are noisy. See raw values in [session-paired-results.json](session-paired-results.json) and the [previous result](../ownership-range/RESULTS.md).

Ordinary shared- and split-MFT kernel fixtures passed, including repeated clean sessions, no-change cold mounts, both user and reserve bytes in stock ntfs3 read-only and unchanged native allocation bitmap. The scope is a specific preallocated DATA ownership path; the metadata/ownership redo is not a full general DATA WAL.
