# Explicit packed C/Rust FFI output initialization, post-baseline gate

Previous qualified 240 matrix is separately documented in `PACKED_FINAL_ENTROPY_BASELINE.md`; baseline normal module SHA `317d65c51d82bf5922af660836f4090c5f9280d73c08558c53e5eeb78e6daf3e`. This narrow correction is not a new disk format or a durability/data-path feature. Do not mix old and new SHA timings. No host install or host mount, no real devices; actual tests confined to private regular-file native synthetic QEMU guest clones.

Ordinary Rust `&mut [u64]`/`&mut [u8]` creation requires initialized elements. Inherited singleton and pair stack plan outputs relied on kernel zero stack config; first verification scratch/bitmap, singleton scratch fallback and partial RMW output edge relied on allocator zero config. Explicitly initialize both plan arrays; packed singleton chooses `kzalloc` for scratch/bitmap and zeroes only partial destination blocks before overlay output FFI. Full overwritten postimages are still copied from captured input, no unneeded full allocation zero. Existing group queue plan aggregate, grouped scratch/bitmap, persistent cache/snapshot/merge/partial work, mount attach work and async read buffers were already initialized. No broad legacy/compressed-path safety claim. Native tested Arch 7.3.8 `.config` contains CONFIG_INIT_STACK_ALL_ZERO=y, CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y, so earlier measured actual conditions did provide initialized bytes, and observed data always exact. Still this portability correction is necessary independent of those build options. No safety config disabled or modified.

## Exact artifact and correctness gates

New normal SHA `231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632`, retained `tmp/hardened-normal.ko`; restored module byte-identical after both delayed variants and all test markers absent. Clean Kbuild (normal/delay/normal restoration logs), pure parser **160 passed, 2 historical ignored, zero failure** (`tmp/hardened-parser-tests.log`). Separate synthetic test-only SHA `72f11b7119dd90b6f258ec7793f6b721c128e63a6510585eeef994446beba4b2` for queue+snapshot delay; `0bf57a7bd697beffefeff67edf51bea74b28b87ecf15178305411f04c3e5e4b1` for joint/fusion test delay. These are never timed normal binaries.

75 actual guest stages (including native recovery) repeated after correction, all exact:

|Gate|Log|Fixture root in `tmp/`|
|---|---|---|
|Normal partial|hardened-partial-normal.log|redo-packed-partial-normal-suite-4d9yxkfy|
|Normal adaptive|hardened-adaptive-normal.log|redo-packed-adaptive-suite-lms22av2|
|Normal fusion|hardened-fusion-normal.log|redo-packed-fuse-normal-suite-52ygd78t|
|Normal joint|hardened-joint-normal.log|redo-packed-joint-normal-suite-_p1dl5ec|
|Delayed partial|hardened-partial-delayed.log|redo-packed-partial-delayed-suite-v3xjkf8d|
|Delayed fusion|hardened-fusion-delayed.log|redo-packed-fuse-delayed-suite-soc4pkjt|
|Delayed joint|hardened-joint-delayed.log|redo-packed-joint-delayed-suite-6_8mbiix|
|Delayed joint max|hardened-joint-max.log|redo-packed-joint-max-suite-pj04t8ul|

Independent raw+trace verifier `~/projects/roadntfs-redo-review` commit `a17c533ac2de7de2a0ed049c25fe5cd2d68085d3`, `verify_packed_hardened_joint.py`, **INDEPENDENT_HARDENED_JOINT_MAX_PASS**. No peer harness import. Actual full-prefix then partial group same/crossowner cut: every prior and new rounded postimage CRC + owner + exact target physical plan, unrelated bytes unchanged, first shared HOME+payload 392 sectors before first successful FF, second 16 sectors tail+cert before next successful FF; prior HOME24 with newer pending full group. Actual HOME EIO 23/24 prior, payload/FF1 prior24 without cert, tail EIO valid new cert with old tail, cert EIO advanced tail without new cert, FF2 EIO advanced tail+valid new cert, all exact native recovery. All four persistent tail/new-cert combinations observed. Warm guard FF0 before any HOME. Max 8×(128KiB−17) rounded full256 with exact preserved leading/trailing edge bytes and prior full pool, no fusion/no spending retiring slots; standalone retirement then ordinary append exact phase sectors [2048,8,2064,8] with successful four FFs, new pending max258 after retired prior, native exact. Normal module byte-identical restoration. This correction doesn't weaken old-or-new or alter strict protocol.

Next qualified high-entropy matched adaptive/native matrix separately for both O_DSYNC+pwrite+fsync+syncfs and **O_DSYNC-only** pwrite durable return + final drain. Native weaker whole-request crash atomicity is explicitly distinguished. No claim universal parity; singleton proof remains experimental fixed-mapping bounded DATA only; full production/native recovery/general metadata/growth audit not completed.
