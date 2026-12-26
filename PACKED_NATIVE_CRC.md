# Packed v2 kernel-library CRC32C candidate (same wire format)

Independent branch from `33ae59b` (verified witnessed shadow v2 and qualified
negative elapsed result). Only the packed v2 CRC helper uses the selected Linux
kernel exported `crc32c(~0U, data, size_t)` with final inversion. Existing Rust
portable table stays unchanged for old undo/other parser uses and pure tests.
Linux headers document reflected Castagnoli 0x82f63b78, no implicit inversion.
No format/certificate/payload/required-witness/ordering/recovery change; the
one extern boundary borrows an initialized immutable Rust slice for exactly
its length. Before **any** private log I/O in attach, checks empty=0,
123456789=e3069283 and deterministic same software/native CRC over aligned and
unaligned lengths through8192, then restores scratch zero. Mismatch refuses.
No global mode/config changes, no custom SIMD or inferred hardware capability.

## Proof

Actual Arch guest 7.3.8, full pure171+2 historical ignored, normal clean
Kbuild/MODPOST/BTF. Normal SHA256
`1e615303ac38c2db77969bbd1821edff1a23212aef0f862041a6ec2527568bcb`
(`tmp/binaries/packed-shadow-normal.ko`), rebuilt byte-identical. Delayed
`9292057caa1e16f0ee4debe6afef4c094e25fa4ee22a5810c9d5f8798bdcbde6`
(`tmp/binaries/packed-shadow-delay-test-only.ko`). Normal guest reports actual
`CRC32C flags=0 optimized=0`: no architecture-specific optimized CRC dispatch
on this exact default emulated CPU; use kernel generic library, not claimed
hardware acceleration. Actual source/known-answer and literal raw CRC proofs.

- Normal `tmp/redo-packed-shadow-normal-suite-nmwuo4lr`: all clean 256-member
  policies and reciprocal old v1/v2 format refusal, exact full raw/native.
- Delayed `tmp/redo-packed-shadow-delayed-suite-uf8beaap`: complete standalone,
  mandatory suffix corruption refusal, both warm guard/error paths, fused
  same/cross/rounded-partial all publication outcomes, disjoint ordinary HOME,
  ring wrap320 ACK and exact native recovery. No safety/path change.
- Max `tmp/redo-packed-shadow-max-suite-xlkaizo5`: full258 no-fit exact forced
  ordinary drain, 4 FF [2048,8,2064,8] sectors and native exact partial edges.
- Reciprocal v2 wire `tmp/redo-packed-shadow-crc-compat-suite-0_5sj4os`: pinned
  old software normal `3c794739…` cut → new CRC recovery, new CRC cut → old
  software reader recovery, both exact witness/head/data CRC/owner/physical
  validation and independent native final. Inputs pinned and unchanged.
- Separate **correctness-only, not a timing sample** emulated `Nehalem-v1`
  CPU `tmp/redo-packed-shadow-crc-cpu-suite-7bbv2r2d`: actual kernel flags4
  optimized1, preflight passes, full→partial 8-member witnessed fused cut
  [200,16] sectors / FF0×2, raw HOME original and required cert/postimages
  literal exact, old software v2 reader on unmodified default guest recovers
  exactly native. Alternate CPU only explicitly permitted for that exact CPU
  correctness archive. Earlier partial feature combination `qemu64,+sse4.2`
  caused PID1 invalid opcode before module load (missing coherent SSSE3
  feature set); artifact `iylyqrsk` preserved, its volume SHA exactly equal
  source seed, corrected with available coherent emulated model. No host
  CPU configuration change, no KVM requirement, no performance extrapolation.

Prepared `scripts/packed-shadow-tuned-bench.py` exact pinned old v2 reference
modes and same candidate policy/native, random high-entropy O_DSYNC-only +
full durable drain, actual CRC runtime counters. No qualified latency claim
from this proof alone. Both candidates preserve existing strict two-barrier
ACK, mandatory witnessed suffix and ordinary final HOME drain. No live
volume or production claim; all guests disposable regular clones only.
