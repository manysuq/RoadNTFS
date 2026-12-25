# Metadata transaction batching: independent VM evidence

Integrated baseline 4c76eb4 + benchmark harness only; optimized 94dfcc5 (shared old/new payload and discontiguous target batch, same durable barriers). All workloads use explicit syncfs per operation (and O_DSYNC data writes), no weaker durability mode. 3 independent VM runs ×3 repetitions per phase, same native synthetic seed preparation and alternating driver order, QEMU TCG 2vCPU/768MiB CPU6–7. Every created/renamed/remaining file exact content and absent unlink paths independently verified through stock ntfs3 RO and ntfscat; original seeds bitwise unchanged. No real device, host mount/module, or native journal compatibility claim.

All 216 benchmark samples retained; substantial host flush outliers included.

| Workload | baseline Rust ms | baseline native ms | batched Rust ms | batched native ms | own baseline/batched |
|---|---:|---:|---:|---:|---:|
| create6 | 110.660 | 21.210 | 109.009 | 20.215 | 1.02× |
| extend6 | 102.080 | 18.340 | 101.329 | 19.373 | 1.01× |
| overwrite48 | 826.089 | 124.002 | 751.669 | 127.488 | 1.10× |
| rename6 | 102.085 | 18.682 | 100.355 | 18.441 | 1.02× |
| resize24 | 404.974 | 67.301 | 386.525 | 70.709 | 1.05× |
| unlink3 | 53.125 | 9.200 | 49.987 | 9.513 | 1.06× |

The custom metadata protocol has seven separate durability barriers (payload, PREPARED, dirty marker, metadata targets, COMMITTED, dirty restore, CLEAN). No barriers removed. Native NTFS3 O_DSYNC + syncfs does not imply the same custom per-operation undo/commit guarantee. All native measured latencies remain substantially lower; batching gives only modest own-latency improvement (~1–10%) despite fewer device write requests.

## Fault evidence: actual write_aio ordinals vs old serial protocol

| Kind | Original serial write events | Actual batched ordinals forced to EIO |
|---|---:|---:|
| resident overwrite | 8 | 7 |
| create | 16 | 10 |
| resident resize | 13 | 9 |
| same-parent rename | 13 | 9 |
| closed resident unlink | 16 | 10 |

45 observed actual write-error transactions plus five verified no-fault ordinal sentinels. Exhausts observed ordinals, not every possible hardware completion schedule. Independent exact old/new payload and physical plan oracles; before PREPARED unrelated/target bytes unchanged; PREPARED permits only verified old/new mixtures; COMMITTED requires all metadata target bytes exact new and dirty marker old/new. Whole raw normalized image equals exact old or new after actual Rust recovery and stock native re-open. Every kind also exercised real QEMU recovery of a deliberately engineered torn/mixed PREPARED image, interrupted rollback, retry and rejection of an impossible unrelated byte with raw identity. Engineered torn images are not claimed observed actual physical torn writes. Resident v2 stores only old payload, so impossible-byte rejection test is outside allowed resident update/USA region; new image known independently in test.

36/36 parser unit tests incl checked workspace sizes, all 5 metadata-kind target completion masks complete/torn (48 failing masks total) and exact durable phase assertions; actual RO/malformed smoke, ordinary RW short-write/fault, data journal read/merged write errors, fragmented data journal native reopen/raw oracle, readstress (actual persistent read/MFT faults), compression suite PASS. Existing baseline has a readlink decode bounds symbol unrelated to metadata; upstream parent fixed independently. No host loads.

Commit 35ee2b3 changes failure oracle from strict serial prefix to independently proven complete/torn old/new target mixtures only; 552dc85 adds labels. Legacy one-block metadata scratch retains serial path for future operation kinds with separate ordering; all existing metadata C callers allocate bounded size via checked Rust query.
