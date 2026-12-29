# Exact cold capture, not a new durability mode

Research on top of the bounded Standard scatter/writeback experiment (#89).
The control first fully audits an externally pinned immutable synthetic seed.
It reads the live mapped metadata with the same locked native transport and
then independently repeats the full parse. The candidate reuses the first
audit **only** if the whole initialized live bundle is byte-identical to that
seed and the requested view is clean. It does not replace a read with a hash,
skip a bystander, trust a previous mount, or change any write or flush.

| Module setting (experimental guest only) | Contract |
|---|---|
| `ordinary_cold_policy=0` (default) | Always perform both full audits. |
| `ordinary_cold_policy=1` | On exact clean equality, reuse the full seed summary and protected run list. Otherwise perform both audits. |
| `ordinary_cold_policy=2` | Test-only: also perform the live audit on an exact match and require equal complete summaries. |

All live payload regions are zeroed before their unchanged, fully checked reads.
Only framing is copied. The first audit initialized the protected spans; the
capture reader cannot mutate those spans. Run-plan construction reads only
that prefix; the rest of the mount still performs its independent ownership
census, projection binding, guard/empty-log and native geometry checks. A
normal second clean session with a prior durable write does **not** qualify as
the original seed, even if directory names, sector layout and lengths agree.
This does not implement restart recovery for an already dirty image.

## Reproduce

Use the repository's existing unprivileged research guest toolchain (Rust
1.100.1, Arch 7.3.8-arch1-1 headers and kernel, QEMU TCG, matching NTFS3),
the standard `RK_SWAP_*` environment and `POOL_TIMING_LOCK`. Create a new empty
OUT directory outside the tree. Never pass a block device. From the repo root:

```sh
python3 -B research/standard-cold-census/stage.py --out "$OUT" > stage-manifest.json
make -C "$RK_SWAP_MODULES/build" M="$OUT" RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
w=research/standard-direct-writer/test.py
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse --modes ordinary-scatter-cold-shadow --calls 1 --second-session --output second.json
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes ordinary-scatter ordinary-scatter-cold ntfs3 --calls 64 --fsync-every 16 --scatter-workload --trials 3 --output matrix.json
python3 -B research/standard-cold-census/report.py matrix.json
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --cold-policy 1 --density sparse --faults file indx flush --output errors.json
```

All measured arms use the **same guest workload**, per-case seed and logical offsets:
64 scattered 16 KiB writes, one fsync per 16 writes, fixed-file overwrite. The
two research arms use the very same binary, selected by an explicit module
parameter. Their expected postimage is independently computed and compared in
full; stock ntfs3 is checked by its native data and metadata outcomes rather
than forced to match research-private layout. This is not a general NTFS
mount option or a physical SSD benchmark.

## First measured result: do not promote the cold equality gate

All 18 timed arms completed. Median initial mount wall time, milliseconds
(three samples each, cyclic order; raw times and individual samples in
`results/matrix.json` and `results/matrix-summary.json`):

| Fixture | Control | Exact-reuse candidate | Stock ntfs3 |
|---|---:|---:|---:|
| Sparse / 25 index keys | 148.5 | 154.0 | 33.5 |
| Dense / 1049 index keys | 328.0 | 346.3 | 44.8 |

It matched the proof in every initial research mount and fell back on every
modified reopen, but it did not beat the matched control on this host. Three
samples on virtualized TCG do not establish an inherent slowdown either. No
request to enable this policy outside this experiment. The live comparison
preserves physical read volume; indexing admission proofs alone is not a
substitute for reducing latency of the fully checked reads.

The independent shadow / two-session case verified exact bytes, protection
sequence 2→4→6 and the regular clean reopen. Three separate QEMU write-error
cases (FILE, INDX, final flush) reported EIO, refused the next ordinary dirty
mount and matched the allowed whole-image outcome. Dirty refusal is **not**
replay or full recovery. No real device was used. Eleven existing host Rust
tests passed. The encoded protocol only supports the explicitly enrolled
synthetic fixed-file shape; results don't imply speed on user NTFS volumes.

## Scattered writes: independent metadata-composition experiment

Keep the same scatter DATA writer, the same completion/error contract and the
same mount path (cold-reuse disabled). Combine the compiled timestamp patches
and paired concurrent metadata writeback already independently tested on
contiguous I/O. For this test use fsync every **four** writes (16 syncs for one
MiB), unlike the every-16-write cold experiment above. Each completed research
arm recorded 16 paired metadata epochs, zero fallbacks, and 18 total checked
flushes including the mount-session guards. Data and metadata are checked by
the same full-image oracle and native reads. Dense shadow also checked the
compiled and independent reference timestamp patches.

| 64 scattered writes + 16 fsyncs, median ms (3 trials) | Scatter control | Compiled + paired metadata | ntfs3 |
|---|---:|---:|---:|
| Sparse | 60.17 | 55.78 | 51.36 |
| Dense | 69.02 | 58.99 | 50.83 |

That is 7.3%/14.5% less elapsed time than the matched research control, still
8.6%/16.1% **more time** than stock. This is a bounded workload, not parity.
Repeat on other hosts before recommending a default. See
`results/scatter-matrix.json` and `results/scatter-summary.json`.

```sh
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density dense --modes ordinary-scatter-compiled-wave-shadow --calls 16 --fsync-every 4 --scatter-workload --output composition-shadow.json
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes ordinary-scatter ordinary-scatter-compiled-wave ntfs3 --calls 64 --fsync-every 4 --scatter-workload --trials 3 --output scatter-matrix.json
python3 -B research/standard-cold-census/report.py scatter-matrix.json --scatter
```
