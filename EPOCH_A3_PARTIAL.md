# A3 partial rounded-disjoint strict epochs (experimental)

Explicit `experimental_redo_epoch_queue_partial` requires existing static
`experimental_redo_epoch_queue`. The original aligned-only admission remains
unchanged when absent. Existing same-SB and online reconfigure guards apply.
The capable reader accepts ordinary partial v3 members on recovery even when
admission is off. Older A3/A2 readers reject pending partial groups fail-closed;
clean native handoff still works. No new on-disk magic or weaker persistence.

Each original caller captures only its original bytes under the existing
16-ticket bound. Keep logical interval and rounded plan distinct: e.g. offset
4096-7, length4096+17 covers three 4KiB postimages. Full rounded spans are at
most128KiB. Same-owner rounded overlap is refused even when byte ranges are
disjoint; different owners still require explicit cross-owner admission and
all physical targets disjoint. Rust independently replans every original
logical request, exact rounded count and physical target array. No allocation,
growth, compression or metadata mutation. No partial group fallback after
entering persistence protocol.

Late RMW happens only after any capacity waits and synchronous drain, under
mount write lock. Existing `read_visible` supplies latest committed overlay
not stale raw HOME; fully overwritten blocks require no read. Partial materialized
postimages occupy a separate initialized bounded 8x128KiB mount workspace
(1MiB extra); full aligned inputs remain borrowed from owning caller. Read
failure conservatively latches group, no post-attempt split. Distinct from
cache, snapshot and bundle. Reuses v3 exact descriptor/CRC ordered certificate,
both durability edges, whole-epoch retirement, warm recovery preflush. Still
an experimental restricted fixed-mapping driver, not native `$LogFile`.

## Evidence (private regular synthetic QEMU images only)

- Normal Kbuild clean; module SHA256
  `d930be5e0d9727fae50c2039965348aac1ef3e88292f14981ad1145449d47e67`.
  Normal rebuild after delayed tests byte-identical; test markers absent.
- `tmp/partial-model.log`: 150/150 pure tests +2 historical ignored.
  New eight-member three-block completion forward/reverse: all210 cuts
  old/new entire group, exact unaffected edge bytes. Additional recovery recuts,
  live overlay RMW across snapshot retirement, trailing allocated slack,
  same rounded range/physical alias/shape pre-I/O refusal.
- `tmp/redo-epoch-partial-normal-suite-hxfysr_k`,
  `tmp/partial-normal-suite.log`: normal 128 writes same-owner 127 grouped
  partial members/254 boundary reads, 128 cross-owner all128 grouped/256 reads;
  aligned control128 writes zero partial reads, same rounded block disjoint byte
  requests two singleton exact both preserved, one serial partial, prior full
  postimage followed by actual two-member partial group with two RMW edges per
  member, same-SB/options. Native read-only verification and entire raw image
  byte-for-byte outside mapped data/private log, native owner/bitmap unchanged.
- `tmp/redo-epoch-partial-delayed-suite-z5winwoy`,
  `tmp/partial-delayed-suite.log`: separate correctness-only module SHA256
  `3d5efd1093a04853f9920df87db8fb4dbdfab903f089ae230cfb4bec2922de52`.
  Actual eight-member single- and cross-owner cuts after all original durable
  ACK/fences with raw HOME still OLD; one cert binds all24 full preserved
  postimages, exact owner/offset/count and CRC. Selected payload/marker write
  EIO no cert/OLD; postflush EIO complete unacked cert/new after replay, all
  callers fail and no split, trace completes all eight exact four-block spans
  before payload FF0, cert then FF-5. Selected worker and tail after all ACK
  cut/recovery exact NEW. No timing claims from delayed module.

No production image, real device, host mount, kernel install or load. Proof
of partial correctness only; matched durable performance remains separate.
