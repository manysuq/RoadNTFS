# Build the isolated v4 DATA + native content-time module

This exports the exact reviewed six-owner kernel source at d43b7da as an actual standalone Kbuild directory. There is one normal source patch and a full SHA-256 manifest, not a series of runtime generator edits. `make` by itself still builds the original target. No new mount default and no host-module installation.

    make v4-lab-source
    make -j2 v4-lab-module KDIR=/path/to/rust-enabled/kernel/build RUSTC=/path/to/compatible/rustc
    # Result: build/roadntfs-v4/rust_ntfs.ko

For an alternate output directory pass `V4_LAB_DIR=/absolute/new/directory`. If it already exists, all source units must still match exactly; otherwise the export refuses to reuse it. Linux kernel 7.3.8-arch1-1 headers, matched compiler, modules and pahole were used in the ordinary QEMU tests. This is intentionally a *fixed* reviewed snapshot, not an installer, and not a production filesystem release. It does not include subsequent MFT-window or sparse clock prototypes. Keeping this candidate pinned prevents unrelated experiments from silently changing the tested code.

Wire v4 is synthetic: preallocated fixed extents, full DATA redo and the target's actual native mtime/ctime, a bounded number of owners per decision, and clean-only remounts. The two-bank resource and kernel configuration must match the positive test. Do not mount real filesystems with it. For the ordinary six-file case see [its entry point](../mount-owner-clocks/positive.py).

Standalone export was linked by Kbuild, then its actual .ko was loaded in a fresh QEMU guest. Six rotating ordinary files completed 32 pwrite plus fsync calls over two writer boots; stock ntfs3 independently read all six files and their native mtime/ctime after each clean close. [Raw ordinary result](ordinary.json). No timing or interrupted-write qualification inferred.
