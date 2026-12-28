# Canonical RTL5 versus distro ntfs3: matched ordinary matrix

The complete #59 driver, **not an earlier S or F prototype**, was assembled
from its canonical sources at 517fcc802ef3fe5d3155f9a8bbdcc29acaa6437b.
[Exact input hashes](stock-baseline-sources.json); built Road module
b1fa7981ad641a1de9263e2428798c80ce632cde967766b2d5b88ecdaf05a114,
stock ntfs3 module a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40.
Arch Linux 7.3.8 / Rust 1.100.1, QEMU 10.0.13 TCG, two virtual CPUs,
512 MiB RAM. Fresh ordinary 128-MiB synthetic regular-file images only;
virtio-blk cache=none. Every mode of each case uses the byte-identical
starting image and same guest app executable. All three repeats alternate
run order; do not treat QEMU timing as real SSD latency or extrapolate to
production. No host module or real disk, no interrupted-operation claims.

Both layouts use the same initial physically fragmented 16-MiB registered
target (3 extent runs) and 8-MiB native reserve (2 runs), split native FILE
groups. Sparse MFT has 77 records, dense has 1101 records (1024 added
resident files). Identical ordinary O_RDWR pwrite/fsync sequences:

* small: 64 x 16 KiB, adjacent aligned ranges, fsync each, 1 MiB total;
* bulk-once: 128 x 128 KiB, full 16 MiB overwrite, one fsync;
* bulk-mib: same 128 calls, fsync every 1 MiB (16 fsyncs).

Road parameters enable wide 2048-page S, buffered borrowed source and
extent submit, common affine native proof, exact live census witness,
and policy2 F4-for-small + S-for-large. No phase timing probes. Actual
64 F4 windows or 2 S2048 / 16 S256 windows are asserted in every run.
The identical app samples actual native SI at each successful pwrite via
fstat (outside pwrite/fsync timers, within total) and captures diskstats.
All timed intervals include ordinary close/unmount; cold = mount+open+
work+close; warm excludes mount/open; fsync sum excludes pwrite and final
clean drain. Modules load and input generation precede timing; independent
readback is after timing. Guest /proc/diskstats vda sectors and flush
requests include all mount-to-unmount I/O in the table (KiB = sectors/2).
Stock small write bytes vary slightly, all displayed values are medians;
individual repetitions are retained, not cherry-picked.

| MFT / workload | driver | mount/open ms | warm ms | full cycle ms | sum pwrite ms | sum fsync ms | drain ms | written KiB / flushes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
|77 / small|Road F4|245.13|338.41|561.27|12.01|300.33|22.94|4384 / 325|
||ntfs3|34.70|97.30|141.20|13.99|72.87|8.91|1528 / 65|
|77 / 16 MiB once|Road S|296.18|465.74|782.40|139.68|156.15|41.15|16448 / 11|
||ntfs3|38.93|161.90|210.22|108.54|40.53|17.34|16392 / 2|
|77 / 16 MiB per MiB|Road S|287.62|269.80|553.15|107.20|119.50|39.54|16560 / 39|
||ntfs3|40.58|193.06|233.64|114.76|59.16|18.23|16512 / 17|
|1101 / small|Road F4|365.36|505.18|870.53|14.89|462.34|31.91|4384 / 325|
||ntfs3|49.71|98.52|141.87|13.85|73.00|10.76|1528 / 65|
|1101 / 16 MiB once|Road S|452.35|407.25|862.37|154.36|203.34|48.42|16448 / 11|
||ntfs3|41.46|158.56|200.03|97.93|38.01|21.37|16392 / 2|
|1101 / 16 MiB per MiB|Road S|347.99|293.18|634.86|110.41|147.63|40.48|16560 / 39|
||ntfs3|40.55|185.22|225.77|101.03|69.04|16.72|16512 / 17|

**36 matched timed mounts, 3840 pwrite, 972 fsync**, 18 Road full exact
128-MiB physical postimages against independent literal owner/DATA/SI/
control model (one writing mount), all 36 exact native target and reserve
visible DATA / unchanged bitmap, native mtime/ctime agrees with live SI,
other SI fields unchanged; stock leaves native target/reserve runlists and
private control unchanged. Each timed image additionally reopens with stock
ntfs3 read-only and both complete file byte streams/EOF verify; read-only
reopen leaves the complete postimage unchanged. Raw exact Road oracles
include all unrelated bytes, not just written file bytes. All starting
images, timestamp tuples, individual pwrite/fsync times, route counts, module/
guest hashes, complete postimage SHA256 and I/O counts are recorded in
[the raw results](stock-matrix-results.json).

Road still loses on every median. Small F4 warm 3.48x/5.13x and cold
3.97x/6.14x the stock time; it writes OLD+NEW bank and DATA HOME, adds
replicated control/native SI publication, and has roughly 5x flush calls.
The S bulk data byte amplification is now almost gone (0.34% / 0.29%
extra total write bytes), but flushes remain greater and mount/open reads
all selected DATA to verify its checksum vector. Stock does not impose
that same enrollment/checksum contract. 16-MiB once warm 2.88x/2.57x;
per-MiB warm 1.40x/1.58x. Cold 2.37x--4.31x for bulk. The sparse-once
pwrite sum in one Road repeat spiked to 552 ms (versus 100 and 140 ms in
the other two); a similar time claim cannot be attributed to one function
based solely on these variable elapsed measurements. F4 transport has
12 separate payload/home synchronous single-block completions per 4-page
write, independent of the five ordered fences; grouping these *inside*
existing stages without changing any fence is a plausible further test.
S-for-small policy1 may avoid the F4 costs where the native layout fits,
but the policy has different native publication timing and layout rotation:
report it separately, not as the same F4 semantics or as a new driver fix.

Reproduce the baseline kernel source at #59 or the baseline matrix commit
before the optional fixed transport experiment. Run in the private
synthetic QEMU environment:

    python3 research/registered-sf/stage.py --out /fresh/private/build
    make -C "$RK_SWAP_MODULES/build" M=/fresh/private/build RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/registered-sf/stock_matrix.py --s-module /fresh/private/build/rust_ntfs.ko --trials 3

This does not qualify unrestricted NTFS writing, growth, namespace
mutation, arbitrary multi-owner layouts, real media or crash recovery.
