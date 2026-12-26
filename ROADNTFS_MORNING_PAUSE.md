# RoadNTFS morning pause / exact handoff

User explicitly paused work to play; stop all builds/QEMU/tests until new
instruction. The last compile finished before pause, no guest for this arena
was launched. Main `~/projects/rust-ntfs-kernel` remains HEAD `1676649`,
no host mount/load/install, no real device changes or remote publishing.

## Proven ordinary buffered candidates

* `~/projects/rust-ntfs-kernel-packed-buffered` normal `fa9bac9284f4490400ec1aa1907931e7e437c75368bb1c090aa358ccb73a10c5`,
  core `21c8a43`, hot exact144 result `de50de5`; actual volatile, fsync/syncfs,
  O_DSYNC, redirty, pre/post-fence error and warm recovery proofs. Explicit
  pagecache ordinary syscall acceptance, not durable strict ACK. Hot matched
  acceptance wins40/72, full durable only1/72.
* `~/projects/rust-ntfs-kernel-packed-buffered-stream` b7a9724 and exact24
  baseline `BUFFERED_STREAM_BASELINE.md`; 16MiB distinct buffered32 full
  cycle ~1463/1755 ms vs native65/74, unnecessary cold reads and 128 epochs.
* Best new proven ordinary **wide** `~/projects/rust-ntfs-kernel-packed-buffered-wide`
  HEAD `c30b20dee8c1b442abf80272924417057fd1aafb`, core8421b1c and normal
  `67d8099891f06b53e28b129f8f3f3cae1a1149d5a8705f9cf02dcba49cf1b84a`,
  `tmp/binaries/buffered-wide-normal.ko`; actual 128/256 full postimage epochs,
  real guard-page pwrite 2048 exact old suffix, exact targeted suffix READ EIO
  before acceptance, full-pool wait/worker failure and old strict reader/native
  recovery. Independent literal raw/trace verifier 06bc01f, base32 normal and
  delayed regression both PASS. Full60 SHA `5acc66e069937e81137344a576e45e3cc14de93a2f762ce4bd4287cf3fcf20c9`,
  `BUFFERED_WIDE_QUALIFIED.md`. Max256 ordinary distinct16MiB acceptance
  serial25.373/native27.945ms, four lanes37.280/native41.264; paired .875/.973.
  Full durable total469.249/497.384ms still native67.121/78.151; paired
  6.941/6.192x slower. All optimized cold writes zero old reads; max16 WB
  epochs,64 FF,66048 write sectors (native32784/2FF). Not full durable parity.
* Best proven strict separate `~/projects/rust-ntfs-kernel-packed-final`,
  hardened d8080ef, docs c8f827e, normal231d05ce…; unchanged.

## Large arena research, **NOT qualified**

Independent pure reference `~/projects/roadntfs-stream-arena-model` ef9295a:
7/7+fmt/clippy,2650 cuts+73 recovery recuts, bounded stage/active and warm
counterexamples. My separate actual-shaped pure model
`~/projects/roadntfs-stream-arena-core-model` d4c811a4d7ecb7837ae54509f0726559b657cac4:
5/5+clippy -D warnings,528 append cuts+360 HOME+361 recovery recuts,64 complete
unacked cases, selected corruption/independent mapping, warm active/clean
reuse, full4096 pages/128 members/18 headers cost8212 blocks and four stable
edges including final drain. Neither model is measured kernel performance.

Actual isolated source assembled here, parent explicitly approved after both
models: Rust/parser b211ef7b855189bcd6d32a022bd339f76242f80f, peer VFS cherry
pick 0c80d78c0122f22bb5f06a042ed6bbdbb46550de (original 9f70a20 in separate
`rust-ntfs-kernel-stream-arena-vfs`). Pure standalone parser165/165+2 prior
ignored, all old packed reference tests retained; exact logs under tmp.
First isolated Kbuild exit0 MODPOST/BTF, no objtool warning, cosmetic warning
about C indentation, unused trait default `publish_redo_marker`, test-only
EMPTY_INDEX. First module SHA
`46d51d6663ada395653207c295326a841cdbd337cb9838f330fb3ab6d54f6144`,
`tmp/binaries/arena-first-build-NOT-GUEST-TESTED.ko`. **Do NOT install/load**:
no actual disposable guest proof or timing yet. Fix cosmetic warnings and
rebuild exact new SHA on explicit resume, then actual independent guest gates.

Wire 4116 blocks (two selectors+18 reserved header pages+4096 data), separate
selector RNTFAS01/header RNTFAD01, selector generation64/member72/data76/
headers80/headerCRC84/CRC4092, fixed data base+(2+18)*4096. Active odd>=3,
clean even>=2 except init1; reserve final clean gen; no reuse until all HOME
and clean selector successfully stable; warm guard even clean. 16MiB single
active atomic WB epoch and external per-member fixed-map proof, no weakened
persistence. Bounded separate stage+active16MiB each, attach work16MiB
transient, state227496 bytes, one inode per WB call, <=128 original independently
replanned members<=32 pages, physical distinctness and rounded logical ranges.
No background checkpoint/snapshot overlap, no old strict grouping. Ordinary
unfenced pagecache writes volatile, fsync must persist whole actual WB epochs;
smaller WB or multiple epochs not whole-stream atomic. Native clean handoff
requires full HOME. User requested pause before actual guest tests.

Peer separate worktree seed script commit b9f4df3, actual seed
`~/projects/rust-ntfs-kernel-stream-arena-vfs/tmp/arena-native-seed-0p_dnef4/volume.img`
SHA `4e52056403db55c1873e75e9b210fb21097dfe3e9685967e96718c67828981af`
(128MiB private regular image; anchor16859136 at69206016, stream.bin owner65
seq1 16MiB run at17207296; tail.bin owner66 seq1 with original physical EOF
slack). Native read exact. Peer preserves own current harness progress.

On resume only: review exact combined C/FFI and heap/stack guards; finish
peer harness; actual normal options/no-fit/short/partial EOF, delayed ACK cut
before HOME for full16MiB, old HOME exact and all selected postimage CRC/maps,
prior active drain fault before reuse, payload/descriptor/selector/flush
errors, post-ACK HOME/clean errors, warm active/clean guard, no silent writes
on format mismatch; native raw exact after explicit drain. Independent peer
review. Only then same-seed new arena/native matched ordinary16MiB acceptance,
fsync/clean drain, all actual kernel counters and high-entropy bytes. Prior
wide numbers contextual because new larger anchor affects geometry. Optional
narrow trusted private DATA-only completion batch after actual proof if useful,
no generic raw helper expansion or safety policy bypass. No parity claim.
