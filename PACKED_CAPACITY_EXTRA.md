# Additional actual packed capacity, wrap, warm-tail, and format gates

Independent isolated checkout exact base `39a9febd6b35609d2db6df412dd273176e516a2c`.
No changed normal production algorithm; only extra test-only hooks under
`RNTFS_TEST_PACKED_CAPACITY`, guest harness and raw verifier. All private
regular synthetic QEMU images only. No installation/mount/device access on host.

## Deterministic complete capacity proof

Delayed correctness-only module SHA256
`f757ef996869cb5c58cefd95a70f7316bd5b58b7cdde144d1b2ad733314c8d8a`,
actual `tmp/redo-packed-capacity-suite-nux_nupu`; initial `tmp/capacity-suite.log`
and `tmp/capacity-resume.log`. First exact eight-member original durable ACK
and immutable snapshot capture witnessed, guest waits marker then launches
remaining groups while five-second test-only snapshot delay. No timing claims.

- **Directory full:** 14 whole epochs/112 original O_DSYNC ACK+fences,126
  physical pool blocks; actual cut raw HOME entirely OLD and all14 directory
  cert/header/data CRC and absolute cursor chain exact. Native replay latest
  exact. 15th group waits on exact occupied directory, first prefix retires
  durably, physical cert slot0 reused with14 pending epochs and exact old
  first-prefix HOME at wrap cut; native latest exact. Worker WRITE EIO in
  first snapshot wakes all8 waiting with EIO; seven exact old-prefix HOME
  blocks and one OLD; no tail retirement, all112 certified ACKs recover.
  Clean capacity wait then 120 original ACKs, peak14 epochs/112 members/126
  pool,2 retire calls, entire unrelated raw and native exact.
- **Payload full before directory:** seven full8×16KiB epochs (56 originals)
  use231 pool blocks including headers; next group33 cannot fit. Actual cut
  old HOME, all56 replay. Eighth waits then payload starts absolute231 and
  physically wraps 27+6 across pool end with remaining live suffix, exact
  header/32 postimage CRCs and native recovery. Worker failure wakes all8,
  exact31 first-prefix HOME blocks and one OLD, all56 replay. Clean64 ACKs,
  peak7/56/231 and2 retire calls.
- **Maximum:** independent prior native-prepared two512KiB seed SHA
  `18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890`,
  8 original128KiB O_DSYNC callers,2 packed header +256 exact full verified
  postimages fill258 pool exactly. Actual ACK cut all old HOME; exact native
  replay. Next max group waits for durable retire, reuses entire physical pool,
  cut exact first-prefix HOME and new certificate. Worker selected merged
  contiguous 32-segment HOME WRITE request EIO (all32 failed; raw entirely OLD),
  next8 waiting EIO, prior8 cert exact and native replay. Initial oracle
  assumed one BH error and correctly stopped; retained same source/module/image,
  refined to actual logged `phys_seg32` and precise contiguous failed blocks
  all OLD, resumed only missing max recovery/fill. Clean16 ACKs peak1 epoch/8
  members/258 payload, total2 epochs/4 headers/516 payload,2 retire calls.

All 21 actual guest stages passed; exact source and module hashes checked,
raw whole image comparison outside private journal and known ordinary targets,
native MFT owner seq/runs verified, no partial group publication. State cap
and no reuse prior to durable tail exercised for directory AND pool, separate
from original first8 ordinary fault/ticket tests. Root informed.

## Packed warm-tail and mutual cross-format refusal

Normal pressure-checkout SHA256
`22edf5cfc1df0f776cb10c102fb337c484ca5231c921366ddf037aa76356f46f`,
Kbuild warning-free, no test marker (different compile path/source line info
from stable peer normal module; no timing use or algorithm change). Actual
`tmp/redo-packed-tail-guard-suite-kwyfdukl`, `tmp/packed-tailguard-suite.log`:
exact one singleton payload FF0→sole certificate FF0→HOME FF0→alternate
retired-tail FF−5 after original ACK+fences. Same-live-device empty remount
trace FF0 before writer exposure, no positive HOME write, eight subsequent
original ACKs reuse absolute epoch9, selected tail epoch/member9/payload18,
independent native and raw exact. Cold empty attach first FF−5, refusal, no
positive writes, entire64MiB image byte-identical, later exact native. Identical
sentinel write only fixed audited PID1 synthetic image as prior guard test.

`tmp/format-cross-suite.log`, actual `tmp/redo-format-cross-packed-e4zcw101`
and `../rust-ntfs-kernel-tailguard/tmp/redo-format-cross-fixed-7401_n1h`:
packed module with explicit packed option on initialized nonzero fixed media,
and exact old fixed-tailguard module on initialized nonzero packed media,
both `LIVE` and explicit `INIT` refuse EUCLEAN. Whole private images byte-for-byte
unchanged. No migration/reformat. Stable fixed and packed modules preserved.
