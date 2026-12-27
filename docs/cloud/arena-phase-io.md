# Phase I/O: bounded contiguous arena writes

Default remains the original path. This experimental alternative changes how a phase gets to the block layer; it does not change the NTFS or private redo format, data CRCs, ordering, selector handling or number of required durability edges.

## Why
16 MiB had been sent as 4,096 buffer-head writes in the WAL phase, followed by another 4,096 at HOME, with a wait after each group of 32. The design proof is kept at page granularity but writes are coalesced: 32 × 512 KiB DATA BIOs per eligible phase. The device may split BIOs. Header and selectors are independent, with their original fences.

For HOME, every authenticated page must agree in both physical-target and payload order. Scattered plans retain the original per-record writer. The C boundary crosschecks private WAL/non-WAL ranges, size, overflow, completion and cache coherence. A guard may fall back only *before* submitting a given BIO. Errors after submission are latched; no ambiguous retry is attempted. The live immutable source stays owned until completion. Recovery attach without the C-side anchor information uses the old path.

## Rotating 5 × 3 cloud guest experiment
Same seed and high-entropy 16 MiB overwrite, fresh synthetic clone for each run. Order rotates through stock ntfs3, original arena, and large DATA BIOs. Same module for both RoadNTFS modes. Correctness gate reads with native ntfs3 and ntfscat; independently rebuilds every expected arena byte, owner, checksum, selector, target and preserves bystander/other bytes. All five large-BIO runs used exactly 4,096 WAL and 4,096 HOME pages. Other paths used no fast pages.

|Block|Driver|Accept ms|fsync ms|drain ms|total ms|
|---:|:---|---:|---:|---:|---:|
|1|native|35.897|65.194|18.041|119.132|
|1|baseline|41.048|315.868|273.372|630.289|
|1|io|37.230|250.667|195.264|483.161|
|2|baseline|38.877|310.369|271.717|620.963|
|2|io|38.068|273.356|227.956|539.379|
|2|native|40.826|40.034|26.722|107.582|
|3|io|37.943|268.867|191.915|498.725|
|3|native|43.277|52.602|16.580|112.459|
|3|baseline|42.322|349.588|369.683|761.593|
|4|native|39.062|52.963|18.696|110.722|
|4|baseline|40.240|365.542|365.680|771.462|
|4|io|89.307|302.961|295.932|688.200|
|5|baseline|114.823|396.376|630.822|1142.021|
|5|io|403.069|277.781|463.021|1143.871|
|5|native|47.141|92.222|19.913|159.276|

Median **within-block** full elapsed ratio: large BIO / baseline 0.869×; large BIO / native 5.014×. Standalone component medians are not paired ratios; one strongly contended block had a 403 ms ordinary acceptance outlier. Data is from a CPU-shared QEMU TCG cloud guest, not physical hardware.

## Recovery / fault-injection
A post-ACK QEMU process kill recovered the complete 16 MiB on a fresh boot. The original acknowledged-data media-fault limit remains: corrupt DATA or header refuses before HOME; loss of the latest ACTIVE selector alone can still choose older CLEAN. This does not claim Windows interoperability.
An actual one-shot QEMU blkdebug mid-span EIO before WAL activation made fsync return EIO. Native HOME stayed old, both selectors stayed CLEAN, and fresh mount read exact old bytes. A separate mid-HOME EIO after acknowledged activation left mixed native blocks plus ACTIVE; fresh unmodified guest replayed all 16 MiB new bytes. Unrelated bytes remained identical. These are two concrete error points, not an exhaustive torn-sector/fault matrix.

## Reproduction
Use the seed and toolchain described in arena-qualification.md. Set `RNTFS_ARENA_VARIANT` to `baseline`, `io`, `crc`, or `both` for the individual guest probe. Run `python3 scripts/arena-phase-bench.py SEED` for the 15 rotating runs; `python3 scripts/arena-phase-eio.py SEED` runs the two actual block errors. The CRC ablation uses the standard Linux CRC-32C convention with initial/final inversion; the independent wire oracle is unchanged. CRC-only had no convincing benefit in a single exploratory default-QEMU-CPU run and is not the selected variant.
