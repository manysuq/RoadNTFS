# Nonresident directory index bitmap

RO directory tree traversal now loads a plain nonresident $I30 bitmap into
1 KiB bounded lookup/iteration scratch (same limit as the existing visited
index-block bitmap: 8192 blocks). It validates actual initialized size and
capacity for the directory's index allocation, rejects sparse/compressed
bitmap streams, and preserves cycle and bitmap-membership checks.
Resident bitmap continues to use the record value directly. No change
to metadata writer or index allocation.

Test: `RNTFS_CPUSET=4-5 python3 scripts/i30bitmap-test.py`. Independent
synthetic fixture moves stock-created resident bitmap of the wide index
(12 blocks, 180 children) into one free cluster and sets its allocation
bit. Native ntfsls names match expected; both Rust and stock ntfs3 in the
same real QEMU enumerate all 180 entries and read each exact payload.
A separate clone with cleared bitmap fails lookup. SHA256 unchanged
for both attached read-only images. Normal parser/RO regression passed.
