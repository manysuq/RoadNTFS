# Actual kernel matched baseline, 065c751

36/36 rows PASS, independent peer verified all distinct successful guest
transcripts, exact native data, unchanged mapping/bitmap, strict redo
normalized nonjournal bytes and both source SHA. Kernel 7.3.8, same
private 64 MiB seed clones, 1 and 32 actual independently prepared
physical runs, 128 KiB O_DSYNC pwrite+fsync+syncfs. FIRST = first write
on open warmed fixture (includes first map proof, NOT cold cache).
WARM = second actual write same FD. 16 additional repeat same-range
calls, includes close+clean unmount final durable drain (async may have
earlier two committed home checkpoints still pending; actual counts
reported). Not a long disjoint/random sustained workload. Native metadata
timestamps differ from strict DATA-only redo. Distinct from previous
historical native and host model matrices. Six rounds per variant/layout.

Median ms:
| Runs | Mode | First | Warm total | Warm pwrite | Sustained total + drain | Drain |
|---:|---|---:|---:|---:|---:|---:|
|1|native|12.954|3.716|3.349|56.725|5.795|
|1|sync redo|19.759|11.159|10.737|202.842|7.196|
|1|async redo|13.676|6.227|5.798|148.533|14.411|
|32|native|14.017|4.647|4.277|73.510|6.234|
|32|sync redo|22.447|11.691|11.223|207.249|7.450|
|32|async redo|13.822|6.579|5.836|159.654|15.723|

Async warm −44.2%/−43.7% vs sync; paired ratios peer .553/.571,
native async warm 1.682/1.434× and sustained 2.619/2.168×.
No native parity, all matched runs remain slower than native in warm and
sustained; first async is close to native. Median sustained sectors
native4352, sync8576, async9000 (async includes pending earlier home
work); actual flush calls native49, sync80, async75. Stronger full
ordinary DATA redo vs native default crash semantics; preserve strict
guarantees and don't claim same native recovery protocol.

CSV SHA256 5f91713d9ab732d5b0920fb28208884a8fd1c56430ac689ba05dc55ef5c2b300.
Exact benchmark module retained tmp/binaries/redo-m3-bench-065c751.ko,
SHA256 5b54ee52fdfc578ff308e41f6afaa13bfcb158ba54d347f6335c9fedd03eaa4e.
