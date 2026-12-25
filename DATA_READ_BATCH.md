# Optional coherent exact old-image DATA capture

Independent kernel prototype branch from separately verified fragmented
target-write group branch `2790c07`. Ordinary data overwrite previously
captured old buffers with one synchronous coherent sb_bread per 4 KiB
block. The earlier fragmented target-write experiment measured 32 old
read requests on *every* first 128 KiB write, including a contiguous
file, and zero such requests on the repeat write. This is a separate
optimization from submission of new target blocks.

The new independent flag
`experimental_journal,experimental_batch_old_data` selects bounded
exact capture of a previously checked ordinary nonresident DATA plan
of 2..32 complete distinct target blocks. Keep the existing default
and one-block serial capture. Compatible with the separate explicit
`experimental_batch_data` target-write group option; the measured prior
and new writers both enable the latter, so the comparison isolates the
old-data read change. No journal format, block count, write ordering,
data durability, recovery, native ownership check, VFS mapping or support
bound change. No blanket production readiness claim.

## Exact safety

The Rust transaction first computes and validates the same full physical
plan and header with the same checks as before. [The existing private
undo journal](FRAGMENT_WRITE_GROUP.md) continues to require the exact old
payload, its checksums and durable PREPARED before any target write.
The new C helper obtains at most 32 coherent buffer-head references
and revalidates physical alignment, bounds, distinctness, mount state
and journal presence. A dirty target is conservatively refused before
capture. The existing inode and mount writer locks ensure stable
ordinary-file data. Linux `bh_read_batch` submits the bounded exact
reads using the *same* buffer-head cache as the original sb_bread,
not a direct-device bypass or speculative reread. Wait every buffer
completion, check that every target is uptodate and not dirty, and
copy the full logical-plan-ordered picture only when all succeeded.
No journal update, no payload checksum/publication or target write
can occur on a failed old-image capture. Failure preserves the existing
mount write latch. The existing serial recovery is unchanged. The flag
cannot independently enable writing and cannot reconfigure a live
mount; read-only/unjournaled requests refuse. The experimental mode
remains explicit opt-in.

## Actual correctness evidence

Fresh checked-overflow standalone Rust suite: **121 passed, 0 failed,
2 existing ignored**. Two added tests: sixteen full serial versus
grouped old-image equivalence combinations (1/4/8/32, contiguous or
fragmented, grouped or serial target policy) with identical final
durable on-disk bytes, target/write group counts and every barrier.
Eighty-eight old-read failure scenarios (each selected block index
in 4/8/32 contiguous and fragmented maps), including reverse/nonprefix
completion and other reads completing despite the one selected error,
prove no log or target write, no flush and exact complete original
durable/live image. Prior 558 completion mask scenarios and all existing
ordinary journal cut models remain PASS.

Real QEMU fault suite on private stock-native prepared regular-file
images: seven injected physical old-data READ EIOs on 1, 4 and 32 run
layouts, actual pwrite fails and the write failure latch engages before
PREPARED; QEMU cut after the failure marker, full-volume SHA exactly
unchanged (including the reserved log). The original serial journal
mount verifies the initial data and leaves the full SHA unchanged.
Stock native ntfs3 remount, ntfscat and ntfsfix -n verify that same raw
image independently. Four more actual post-old-capture write faults
(old log, PREPARED, target and CLEAN publication) with both batching
options enabled verified exact old payload, checksums/target ownership
and exact whole nonjournal serial rollback. Old and new data images,
runlist and allocation bits are checked independently. The independent
option guards and actual four unaligned O_SYNC ordinary pwrite/RMW
operations over 32 physical runs, fsync/syncfs, EOF boundary and exact
outside-write bytes passed. These tests do not imply native NTFS
$LogFile/Windows recovery compatibility.

## Evidence and measured result

The initial two-round 16-sample comparison reproduced the predicted
first-write improvement while the repeat warm path remained essentially
unchanged. Retained separately. A new complete randomized six-round
matrix (72/72 independently verified) then compared exact prior module
`ac38bb6f...` with target-write grouping already enabled, current
`f7b6ad67...` with both explicit groups enabled, and actual stock
**kernel ntfs3**, on the same Arch 7.3.8-arch1-1 QEMU TCG guest,
2 vCPU/768 MiB cores 8–9, cache=none raw regular file, 512-byte sectors.
No other local heavy task ran during the final benchmark, and idle
CPU at start was verified. One original seeded image for each physical
layout, cloned fresh for every variant/case; randomized order each
round. O_DSYNC, ordinary 128 KiB pwrite, fsync, syncfs, then exact
complete logical readback. First and repeat timed separately on the
same open FD. Every sample includes stock native remount, independent
raw/ntfscat verification of final logical and initialized size, amount
of native allocation, exact physical backward/forward LCN map and volume
bitmap. Every Rust image additionally matches the entire original raw
image except the journal and exact target bytes. Nothing was filtered
based on time.

| Physical runs | Phase | Prior median (range), ms | Both groups median (range), ms | Native ntfs3 median (range), ms | Relative elapsed change; paired wins |
|---:|:---|---:|---:|---:|---:|
| 1 | First | 28.749 (27.745–29.848) | 26.336 (25.926–27.435) | 6.525 (6.388–6.738) | 8.39% faster; 6/6 |
| 1 | Repeat | 10.939 (10.611–11.079) | 11.109 (10.671–11.699) | 3.555 (3.482–3.662) | 1.56% slower; 2/6 |
| 4 | First | 31.277 (30.181–31.483) | 27.022 (26.259–28.039) | 7.013 (6.606–7.662) | 13.61% faster; 6/6 |
| 4 | Repeat | 11.383 (11.212–12.468) | 11.401 (11.082–11.849) | 3.712 (3.624–3.801) | 0.16% slower; 4/6 |
| 16 | First | 31.428 (30.035–31.821) | 28.261 (26.889–28.466) | 7.413 (7.127–7.579) | 10.08% faster; 6/6 |
| 16 | Repeat | 11.461 (11.043–12.563) | 11.417 (11.123–11.754) | 4.058 (3.767–4.272) | 0.38% faster; 3/6 |
| 32 | First | 33.000 (31.690–34.261) | 28.938 (28.595–29.440) | 8.210 (7.612–8.379) | 12.31% faster; 6/6 |
| 32 | Repeat | 12.011 (11.815–12.175) | 11.925 (11.528–17.614) | 4.532 (4.387–6.035) | 0.72% faster; 3/6 |

For all four first-write layouts, old/new ranges do not overlap and
all six paired trials favor the new grouped capture. This is a meaningful
first-write result in this exact workload. No substantive repeat warm
speedup: the old blocks are already cached. The 1-run repeat median
is slightly worse; the 32-run repeat 17.614 ms outlier remains included.
There is no general speed/production claim. The actual native driver
still has much lower elapsed time. It does not implement this private
ordinary-data undo protocol and is not claimed to promise identical
crash data guarantees.

Both Rust modes show exactly the same completed virtual device counts:
32 old data read requests first, zero on repeat; 9/12/24/40 write
requests for the four physical layouts; 528 written sectors and 5
completed flush requests. Native 6/9/21/37 writes, 272 sectors, 3 flushes.
Lower elapsed time is due to overlapping exact read completion waits,
not fewer bytes, requests, checks or durability barriers.

## Reproduce / artifacts

```sh
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/data-read-fault-test.py
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/fragment-write-bench.py \
  --rounds 6 --variants readprior readgroup native \
  --baseline-sha ac38bb6fc43a76841083befb5d6b2cba7589869d925e896eec7b619ded6b678a \
  --output data-read-compare.csv
```

Ready baseline/current modules and standalone test binary are preserved
in `tmp/data-read-baseline.ko`, `tmp/data-read-verified.ko`,
`tmp/data-read-models`, hashes in `results/data-read-local-binaries.sha256`.
Actual results `results/data-read-compare.{csv,txt}` (final) and
`results/data-read-smoke.{csv,txt}` (preliminary);
`results/data-read-model-tests.txt`, `results/data-read-fault-checks.txt`.
Full original guest logs retained in local tmp. Only private
regular-file QEMU images, no host privilege, host mount, user Data,
system configuration or public branch; at least 10 GiB disk reserve.
