# Ordinary Standard write-path research, separate opted-in stages

The stages stack on draft PR #88's existing `rntfsstdord` registered synthetic overwrite profile. They do **not** make a general writable NTFS driver, change the normal/default mount path, erase or create a native `$LogFile`, implement native replay, weaken strict redo/Witness-S, or prove crash recovery. The explicit lab grant, exact enrolled fixed DATA extents, sole filesystem writer, 4KiB groups, 512-byte logical sectors, actual native scope comparison, volume DIRTY primary/mirror, fully completed DATA before FILE and I30, checked shared flush and exact postimage before success all remain. Errors latch the mount; dirty reopening refuses. Coherent cache readback is not independent NAND inspection. A checked flush assumes the storage contract is truthful.

All experiments ran only ordinary processes in generated disposable regular-file QEMU images on an extracted Arch Linux 7.3.8-arch1-1 guest. 2 guest CPUs, TCG/no KVM; Arch Rust 1.100.1, QEMU 10.0.13; host GCC14.2/pahole1.30 inherited version warnings versus original kernel build. No real device, host kernel install/load or real power-loss test. `sparse`/`dense` are 0/1024 name-space bystanders, not sparse DATA. Benchmark arms were rotated, same guest app and fresh identical seed per fixture, native independent final read-only verification and Road exact full raw reference + clean original-pin reopen. Stock final content/timestamps and native reopen checked, not a byte-identical native log/counter model. Stock error and recovery contract differs; this is a matched successful workload, not equivalent failure semantics. Timing is guest elapsed pwrite/fsync/drain under TCG; warm wall includes drain, sum fsync is separate. Avoid cross-run ratios without paired trials; substantial noise.

## Stages

1. `standard-pair-writeback`: submit independent FILE/INDX timestamp writeback ranges before joining both, retaining VM dirty/writeback protocol and prewrite errseq. 132 exact successors across long/two-session shadows, 6 actual virtual FILE/INDX/shared FLUSH failures. First page was still pending at second submission in all 132 epochs (not device-level overlap proof). Pair-only timing incomplete: 13/18 successful arms; unchanged ordinary control timed out, so do not claim full matrix.
2. `standard-bound-selected`: 424-byte mount proof and 6336-byte caller-owned stamp scratch; independently bind same four native physical+wire coordinates and disjoint selected tree path. Compiled INDX exact immutable raw spans include USA replacement bytes outside mutable duplicate. 7/7 pure tests, 132 previous local/full successors and exact scoped proof shadows, 6 actual QEMU errors. Bound+pair factorial 30/30 arms; one dense aggregate fsync median within 0.6% of stock, paired ratios 1.00/1.67/0.99; not replicated general parity.
3. `standard-raw-stamp`: 712-byte FILE proof compiles exact immutable raw spans and canonical name/timestamp/allocated size relation, direct reseal including selected duplicate crossing USA. 9/9 pure tests, 132 raw→bound→local→full shadow epochs, 6 QEMU errors. 18/18 matched unshadowed; producer CPU reduced but stock remains faster.
4. `standard-coherent-wave`: optional direct two-BIO metadata wave on the SAME pinned coherent clean bdev cache folios, sorted trylocks, exact predecessor under both locks, no dirty/writeback bit manipulation. Join all, restore uptodate only actual success, checked errseq/flush/postimage. Fallback only pre-mutation contention to old checked pair. 132 exact producer shadows, 6 actual failures. Independent filtered tracefs proof with drop_caches: 102/102 events per fixture; 16/16 both actual device request issues before first completion, DATA complete before meta, both meta complete before flush complete before ACK, zero fallback; earlier overflowed trace discarded. 18/18 timing shows no robust speedup over pair transport: retain research opt-in, not preferred default.
5. `standard-compiled-stamp`: 96-byte raw mirror-guard and selected I30 duplicate tape. Guard raw immutable bystanders/replacement words exact; valid dirty word and tags; initial selected entry decode binds all immutable attributes; runtime exact mutable duplicate and tag check. 11/11 pure tests (every guard byte mutation and every duplicate offset across five USA geometries), 132 compiled/raw/bound/local/full shadows, 6 actual failures. 18/18 matched raw+pair/compiled+pair/stock. Producer elapsed sparse6.25→4.17ms (-33%), dense6.30→3.59 (-43%); wall noisy, no general parity.
6. `standard-scatter-epochs`: do not prematurely end an ordinary writeback epoch on each increasing VCN gap. Existing validated multi-member batch admits distinct ordered pages only, not gap filling; retains WB refs until same checked durable completion. No merging different application fsyncs, no default or strict path change. Base kernel `writeback_iter` ascending access, split if nonincreasing or page/member cap reached. This is a material gapped-workload change, not a speed hack for one-fsync-per-write. Six smoke arms; 64 writes/16 fsync full shadows both fixtures, 16 batches, not 64. Page limit10: [10,10,10,2] pages. Member limit128: 160 writes/one fsync produces [512,128] pages and [128,32] members, both exact. Ten actual QEMU error arms first/last DATA, FILE, I30, shared flush × two namespaces: on DATA failure both timestamp groups remain old and no metadata submitted; on metadata failure failed group remains old; others can complete. All fail first and subsequent fsync/write EIO5, zero acknowledged batches, dirty copies stable, EUCLEAN117 reopen, full raw model. Failed flush after successful writes may read as new after orderly QEMU shutdown but no ACK. 36/36 timing, same pwrite/fsync counts each group. 64 writes /4 fsync: 2.5× faster warm wall than previous ordinary in both density medians, but 1.50–1.58× stock elapsed. 6 checked flushes vs previous 66; stock 5. All selected folios remain pending until checked batch completion. No reduction of application fsync obligation.

## Reproduction

Example (from repository root, prepared guest-only build tooling):

```
python3 research/standard-scatter-epochs/stage.py --out /absolute/private/build/scatter
make -C "$RK_SWAP_MODULES/build" M=/absolute/private/build/scatter RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
python3 research/standard-direct-writer/test.py --module /absolute/private/build/scatter/rust_ntfs.ko --modes ordinary-raw-pair ordinary-scatter ntfs3 --calls 64 --scatter-workload --fsync-every 16 --trials 3 --continue-vm-timeout --output /absolute/private/results.json
python3 research/standard-scatter-epochs/fault.py --module /absolute/private/build/scatter/rust_ntfs.ko --output /absolute/private/faults.json
```
Each layer has its own stage generator and `results/` exact evidence. The common runner was extended as new opt-ins were added; every row records the actual guest binary/module and seed/postimage hashes. Failure/timeouts are not benchmark values. See `manifest.json` for decoded evidence SHA256 and tested module hashes. Pure tests via `rustc --edition=2021 -O --test <generated stage>/direct_native/lib.rs` in a scratch directory. All proof runs use exact byte comparisons, not SHA as a substitute for byte equality.

## Exact matched medians

### Bound factorial, 64 individual fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary | 3 | 188.48 | 165.76 | 367.67 | 3104 | 66 |
| sparse | ordinary-pair | 3 | 144.54 | 124.05 | 291.86 | 3104 | 66 |
| sparse | ordinary-bound | 3 | 188.96 | 159.44 | 486.76 | 3104 | 66 |
| sparse | ordinary-bound-pair | 3 | 147.87 | 124.67 | 307.30 | 3104 | 66 |
| sparse | ntfs3 | 3 | 91.62 | 74.93 | 129.82 | 2944/2992/3072 | 65 |
| dense | ordinary-pair | 3 | 234.43 | 211.85 | 754.57 | 3104 | 66 |
| dense | ordinary-bound | 3 | 167.78 | 143.03 | 654.30 | 3104 | 66 |
| dense | ordinary-bound-pair | 3 | 135.47 | 111.09 | 572.92 | 3104 | 66 |
| dense | ntfs3 | 3 | 129.75 | 110.43 | 169.46 | 3024/3056/3072 | 65 |
| dense | ordinary | 3 | 168.72 | 145.14 | 518.95 | 3104 | 66 |

[Complete evidence](../standard-bound-selected/results/factorial.json).

### Raw FILE, 64 individual fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary-bound-pair | 3 | 129.74 | 108.99 | 354.56 | 3104 | 66 |
| sparse | ordinary-raw-pair | 3 | 132.64 | 111.05 | 402.20 | 3104 | 66 |
| sparse | ntfs3 | 3 | 91.14 | 75.99 | 128.74 | 2944/3040 | 65 |
| dense | ordinary-raw-pair | 3 | 121.41 | 99.18 | 439.28 | 3104 | 66 |
| dense | ntfs3 | 3 | 86.76 | 71.65 | 129.57 | 3024/3040 | 65 |
| dense | ordinary-bound-pair | 3 | 132.49 | 103.61 | 470.32 | 3104 | 66 |

[Complete evidence](../standard-raw-stamp/results/matrix.json).

### Coherent wave, 64 individual fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary-raw-pair | 3 | 113.69 | 95.09 | 296.13 | 3104 | 66 |
| sparse | ordinary-wave | 3 | 120.19 | 99.80 | 282.61 | 3104 | 66 |
| sparse | ntfs3 | 3 | 75.49 | 61.14 | 112.87 | 2864/2880/3024 | 65 |
| dense | ordinary-wave | 3 | 129.36 | 108.90 | 495.34 | 3104 | 66 |
| dense | ntfs3 | 3 | 96.24 | 73.21 | 139.13 | 2880/3040/3072 | 65 |
| dense | ordinary-raw-pair | 3 | 118.06 | 97.52 | 417.69 | 3104 | 66 |

[Complete evidence](../standard-coherent-wave/results/matrix.json).

### Compiled stamp, 64 individual fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary-raw-pair | 3 | 123.82 | 102.88 | 375.12 | 3104 | 66 |
| sparse | ordinary-compiled-pair | 3 | 129.35 | 108.43 | 307.18 | 3104 | 66 |
| sparse | ntfs3 | 3 | 109.56 | 92.06 | 150.81 | 3040/3056/3072 | 65 |
| dense | ordinary-compiled-pair | 3 | 118.60 | 98.96 | 495.95 | 3104 | 66 |
| dense | ntfs3 | 3 | 83.94 | 69.61 | 120.92 | 2944/3008 | 65 |
| dense | ordinary-raw-pair | 3 | 129.73 | 106.91 | 442.35 | 3104 | 66 |

[Complete evidence](../standard-compiled-stamp/results/matrix.json).

### Scatter, 64 gapped writes / 16 user fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary-raw-pair | 3 | 118.33 | 99.16 | 279.80 | 3104 | 66 |
| sparse | ordinary-scatter | 3 | 86.37 | 60.28 | 317.77 | 2336 | 18 |
| sparse | ntfs3 | 3 | 42.61 | 27.75 | 80.13 | 2304 | 17 |
| dense | ordinary-scatter | 3 | 65.28 | 46.08 | 364.72 | 2336 | 18 |
| dense | ntfs3 | 3 | 51.57 | 35.28 | 86.10 | 2304 | 17 |
| dense | ordinary-raw-pair | 3 | 127.80 | 106.34 | 456.57 | 3104 | 66 |

[Complete evidence](../standard-scatter-epochs/results/matrix-g4.json).

### Scatter, 64 gapped writes / 4 user fsyncs

| Namespace | Mode | Verified | Warm ms | Sum fsync ms | Cold ms | Sectors | Flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| sparse | ordinary-raw-pair | 3 | 126.55 | 106.99 | 311.28 | 3104 | 66 |
| sparse | ordinary-scatter | 3 | 50.19 | 27.52 | 208.03 | 2144 | 6 |
| sparse | ntfs3 | 3 | 33.35 | 17.09 | 70.56 | 2112 | 5 |
| dense | ordinary-scatter | 3 | 51.17 | 29.79 | 434.44 | 2144 | 6 |
| dense | ntfs3 | 3 | 32.35 | 17.34 | 74.86 | 2112 | 5 |
| dense | ordinary-raw-pair | 3 | 127.59 | 103.95 | 427.59 | 3104 | 66 |

[Complete evidence](../standard-scatter-epochs/results/matrix-g16.json).

## Remaining limitations

General writable mount, native LFS creation/producer/restart/redo/undo/recovery, namespace and allocation changes, arbitrary hardware, power cut qualification, and full lockdep configuration are unsolved and not claimed. Cold mount verification remains a large cost. Future work can reduce transport and repeated parse/lookup overhead without dropping exact scope, changing existing acknowledgement guarantees, or inferring native recovery.
