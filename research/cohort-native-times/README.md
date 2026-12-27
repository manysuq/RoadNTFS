# Two native FILE timestamps in the same DATA decision (v4, ordinary prototype)

The earlier v3 DATA pilot acknowledged data without advancing native NTFS content timestamps. V4 includes captured per-owner times and the actual native 4-KiB MFT group postimages in each ordered bank. Two 1-KiB FILE records in the same 4-KiB group must be **merged**, not independently written in arrival order. Distinct groups are sorted and checked against user DATA and control locations. The next publication reads the immediately prior selected SI postimage when its native HOME is still pending. Final close drains the complete selected DATA and native groups.

The accepted pwrite stamps its dirty folios under folio lock. Across a batch the greatest per-owner *operation rank*, not the largest wall-clock value, chooses the native content modification and change time. The old USN/fixup layout, creation/access ticks, other residents, mappings and other FILEs are preserved. The bounded mount admits at most two existing normal initialized files of at most 16 MiB and has no allocator/size-changing path here. On any non-clean cold selector the prototype refuses the open. No interruption/device-loss recovery qualification, FILE_NAME secondary timestamp reconciliation, external mount concurrency, or production fitness is claimed.

## Ordinary checks
- `si_fixture.py`: two genuine native record layouts, independent expected-byte encoder, offline and stock reader.
- `check_v4.py`: two mutable files, clock moving backwards. Two clean sessions in each of two volumes: real owners 64/65 sharing one native 4-KiB MFT group, and 64/68 in two different groups. Two writer fds with three synchronized pairs per session: 24 completed individual pwrite/fsync calls, 12 joint decisions.
- Every resulting 128-MiB image is verified byte for byte outside the private journal, including both entire files and $Bitmap. The private v4 descriptor is independently decoded, including computed old/new native MFT group checksums and postimages. Four fresh stock ntfs3 read-only boots additionally verify both files and both persisted native times. See [ordinary measurements](ordinary-shared-split.json).
- `paired_time.py`: one existing 16-MiB file; 64 sequential, aligned 16-KiB pwrite calls and individual fsyncs, total 1 MiB written. Three rotated triples using the same seeds, v4 binary, QEMU guest and paid final unmount. All nine also verify the final on-disk SI ticks against the live fstat, as well as native data/bitmap. [All 576 latencies, counters, timestamps and drain](single-64x16k.json).

| 64×16 KiB | Median total, ms | Written KiB | Flush |
|---|---:|---:|---:|
| v4 inline DATA+SI | 641.90 | 3328 | 256 |
| v4 pipelined DATA+SI | 504.16 | 3076 | 130 |
| stock ntfs3 | 398.72 | 1536 | 65 |

Within-trial pipelined/stock total elapsed: **1.514× / 1.180× / 1.085×**; pipelined/inline **0.785× / 0.981× / 0.478×**. Medians of paired ratios are not ratios of column medians. Warm measurements after opening include the first write admission; this is QEMU TCG, not a physical-disk performance claim. Compare this row only internally. The earlier v3 rows did not write native SI. Other schedules, metadata semantics and crash qualification are independent.
