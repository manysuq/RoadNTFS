# RoadNTFS overnight strict DATA journal — final experimental checkpoint

Completed 26 Dec 2026 UTC / 27 Dec Vladivostok before 07:00 local.
All work used separate clones and authorized regular-file synthetic NTFS
images inside disposable QEMU guests. Main `~/projects/rust-ntfs-kernel`
remains `1676649`; no real Data, host mounts/kernel installation, or external
publication. No binary or useful proof removed. No claim of production safety
on arbitrary NTFS images or of universal parity with ntfs3.

## Recommended proven baseline: hardened packed v1 adaptive highwater

* `~/projects/rust-ntfs-kernel-packed-final`, source code
  `d8080ef177866d4725c062b01892d82f2f2e6caa`, latest result docs
  `c8f827ec5df89f9ea1611b6c6eee3f47128ce36a`.
* `rust_ntfs.ko` and `tmp/hardened-normal.ko` SHA256
  `231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632`
  both verified present. `PACKED_FINAL_FFI_HARDENING.md` and
  `PACKED_FINAL_QUALIFIED.md` describe exact tests and all metrics.
* 160 passed +2 old ignored, 75 actual synthetic stages, independently
  checked. Real kernel exact mapped bounded nonresident full/partial DATA
  overwrites, up to 8 actual concurrent writers per epoch, 16 captured
  tickets, 274-block packed anchor, 14-dir/258-pool with bounded capacity,
  native owner/sequence/map proof, strict payload persistence before
  certificate and certificate persistence before ACK; asynchronous
  checkpoint, merged exact latest HOME postimages, warm verified selected
  frontier stabilized before replay/reuse, native clean final drain.
* Two independently qualified 96-row matrices on one restored normal
  binary (192/192 exact): `tmp/packed-final-entropy-bench-suite-4vjtdkef/matrix.csv`
  SHA `a48de050065cfda6a75d40196629201b93a79e75461ec362ad30f3c76429c1b2`,
  and `tmp/packed-final-dsync-bench-suite-bp1tmh7a/matrix.csv` SHA
  `8d8031a3f8061a5a9d4ebc2bd6d133134bb2496e51e738972ada9dcc285dc8e0`.
  Same high-entropy bytes, O_DSYNC and final drain, 6 randomized runs each
  on 1/32 native extents; first matrix also per-call fsync/syncfs.
  Paired sustained adaptive/native ratios (1/32 runs), fenced:
  small1.181/1.148, wide1.312/1.197, partial1.274/1.225, serial2.094/1.661;
  fair O_DSYNC-only: small1.315/1.327, wide1.448/1.239,
  partial1.394/1.323, serial2.212/1.705. No paired sustained wins vs native.
  Native warm wide32 near parity in one qualified series; not sustained,
  generalized, or physical-media parity. Prior 240 baseline about
  3.6–4.6× gain over strict singleton through real concurrent grouping.

## Independently preserved experiments, not promoted

Paths are local under `~/projects/`; each branch and its documented logs,
normal/test-only binaries are retained. Results not mixed across SHAs.

| Checkout | Exact saved commit | Key result / retained evidence |
|---|---|---|
| rust-ntfs-kernel-packed-payload-batch | b6dc598fe4514096d4aa4df32512f5be77528793 | 163 pure +2 old ignored, real full258 and wrap27+6 payload completions before one barrier, all I/O failures exact, old v1 reader recovers; matched72 modest/no robust gain. Normal/delay/joint max binaries in `tmp/binaries`. |
| rust-ntfs-kernel-packed-shadow | 33ae59b3506efcc832bdc38bc999228398f57d90 (core 0abbc61279cd32638f4b5d056a4917a4824fc87c) | Incompatible explicit v2 required-suffix witnessed shadow retire, standalone and fused; 171+2 pure, actual all4 tail/cert outcomes, warm/required corruption refusal, disjoint/wrap/max; separate peer independent model25/2440 new cuts. `PACKED_SHADOW.md`, exact240 high-entropy; lower sectors/flush but no robust elapsed gain. SHA normal3c794739… preserved. |
| rust-ntfs-kernel-packed-native-crc | 0a01b43b5962b2a09a05b282832700ee408423fb | Exact kernel-local CRC32C wrapper, prelog software/native known answers and unaligned checks, 171+2 pure, actual normal/delay/max/reciprocal wire and CPU correctness-only coherent emulation with accelerated dispatch. Old Rust software reader recovers exact. |
| rust-ntfs-kernel-packed-shadow-frontier | 0be7c77ee43ce10048b583b0dc1186e6bb625e3f (core d8c76ae921d133dddfc9477cac9c76657fca2478) | Bounded reverse latest target proof exact identity, 54225 exhaustive and20000 deterministic histories, 174+2 pure, exact actual full shadow gate. No format/ABI change. |
| rust-ntfs-kernel-packed-shadow-tuned | 43dfdc09ba51e5d2d3e2aa16a8f108da28f34277 (core b5b3f4b7da661b7b971bacbe539f905112fae8b3) | Combined CRC + frontier, 174+2 pure and complete actual shadow/max/warm/reciprocal/CPU gates; normal a3bb81d8…; `PACKED_SHADOW_TUNED.md`; exact qualifying360 SHA `5c77c47fe0a6bb399306b39f19bafbc7362009b15bd59f70eb9f6615127453e0`, no robust elapsed improvement. |
| rust-ntfs-kernel-packed-shadow-async-proof | c095c7cde7f5f4bfd0857a4b6f94bdc83440ed39 (core 5420a68) | Last off-lock proof: 178+2 pure, new actual concurrent C durable ACK while captured A/B proof held, exact required B/optional C old HOME cut, tail WRITE/FF EIO/warm and disjoint ordinary HOME, independent raw checked. Normal SHA75719ea0… and delay cee86523… pinned `tmp/binaries`. `PACKED_SHADOW_ASYNC.md`, exact240 SHA `8832580ef12ce0952beaf486a723ef96d322641b9a32bbd90744603e8b6e9d6e`. 103 normal proof ACKs, 130 captures,118 witnessed retires,12 fallback HOME. Serial vs synchronous shadow paired .933/.947, but vs adaptive1.018/1.013, no robust overall gain, all60 off-lock/native sustained comparisons slower. |

Additional independent models and earlier fixed/v3/wide32/epoch/metadata/
allocation experiments are preserved in their separate checkouts. Important
architectural results: variable packed pool with 14 directory slots on the
same 274-block resource instead of fixed slot waste; hot coalescing; real
multiowner and bounded eight-member queue incl disjoint rounded partial
RMW; adaptive bypass avoids mandatory gather for lone writers; recovery
flushes verified selected live bytes AND selected tail even empty before
reuse. Peer separate combined-head model17/2748 cuts remains research,
not an actual kernel format. One-edge generic content commit or buffered
acceptance would change the established guarantees and is not reported as
strict speed parity. Cross-process accounting research not promoted.

## Limit and stop decision

This experimentally proven DATA path covers fixed allocated nonresident
writes with checked identities/mappings; it is not the native NTFS
`$LogFile`, not unrestricted metadata/mapping changes, not Windows
automatic recovery from private dirty state, not generic media corruption
proof. Native O_DSYNC returns durable data but ordinary in-place updates do
not provide the same whole-request crash old-or-new guarantee; our matched
comparisons retain the stronger protocol, expose native times, and include
final full HOME drain. No measured native sustained parity. Strict serial
has two ordered persistence edges, native roughly17 flush requests vs our
35–38 in these 16-write runs, and full postimage HOME/journal bytes. More
CPU tricks, barrier submission and shadow retirement lowered some overhead
but did not establish general elapsed superiority. No more new heavy tests
started after final qualifying240; preserve separate v1 baseline and v2
research rather than promote a negative speed result.
