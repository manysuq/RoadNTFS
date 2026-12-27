# Bounded transport for the normal native MFT census

A new generic overwrite owner still undergoes the complete native FILE scan, physical extent overlap checks and allocation validation. No cached ownership proof, no skipped active attributes. For supported geometry an optional transport first computes up to 32 actual 4-KiB MFT page addresses and submits them to the normal buffer-head cache as a batch. All four 1-KiB FILE records per page still go through the same parser. The tail and unsupported transport geometry fall back to the original scalar reader. No write policy or persistent data-format change. The window is **off by default**.

Six separately existing 512-KiB native files on a normal 128-MiB fixture with **280 initialized native records**, 192 extra resident user files. Twelve 16-KiB pwrite+fsync operations, two to each owner, then close/unmount. All six files, selected native SI times and allocation bitmap validated outside timing on every case. The large profile's init/seed is outside timing. Kernel 7.3.8, QEMU TCG; chronological rotated triples.

| Mode | Warm then full drain, median ms | Cold mount + workload + drain, median ms | Full outgoing write / flush |
|---|---:|---:|---|
| scalar | 208.44 | 518.78 | 580 KiB / 26 |
| window | 148.34 | 426.81 | 580 KiB / 26 |
| ntfs3 | 71.1 | 138.6 | 288 KiB / 13 |

Window/scalar paired elapsed 0.480×, 1.364×, 0.822×, window/ntfs3 1.810×, 3.999×, 1.570×. Six fresh censuses totalled 9.24, 15.01, 8.70 ms versus 11.15, 13.31, 12.63 ms; 18 windows (420 blocks) across the six owners. Both hypotheses vary between trials; do not credit the transport with all elapsed differences or enable by default. Per-call timing, raw guest reads/writes, true SI and 108 individual ACKs in [JSON](six-files-280-records.json).

The extra resident files model normal directory density, not 280 open, dirty, or concurrently writing files. Read traffic is cold separately, fsync is measured fully, power-loss is not tested, and no new tolerance of unsupported native metadata is claimed.
