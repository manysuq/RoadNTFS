# Actual kernel M5: batched descriptor + payload

New explicit async-only experimental_redo_batch_payload option. Same
persistent format, same strict full-DATA payload→flush→marker→flush,
unchanged separate home→flush→tail→flush. New narrow 33-block maximum
completion batch sends the descriptor and up to 32 contiguous 4KiB
payload buffers together, waits for all completions before durability
flush. All references acquired and prechecked before dirtying buffers;
no marker included in that batch. Existing generic batches stay capped
at 32 and unchanged. No change to old undo or synchronous redo default.
Same active SB mode mismatch rejected; no live option changes.

Pure regression covers all non-prefix completion subsets of a 3-block
record phase and ensures no marker on phase failure; full model suite
126 passed, 2 historical ignored. Kbuild passed. Actual isolated QEMU
M5 suite PASS (tmp/redo-m5-suite-omfuuw9z; tmp/redo-m5-suite.log).
Actual maximum 128KiB O_DSYNC ACK, fsync/syncfs/overlay read succeeded,
then abrupt cut with raw home old and durable descriptor/marker seq2
binding all32 postimages; independent native clean recovery is exact.
Actual ordinary merged WRITE EIO at descriptor/payload phase (kernel
reported phys_seg 33), no marker or home change, all further I/O refused,
independent native recovery exact old. Independent peer checker verified
2/2 images, physical plans, CRCs, data and selected WRITE sector.
Verified module tmp/binaries/redo-m5-verified.ko SHA256
9f1e33bffd69e49efa4c3868f4cd5b5acb667990f59c0943d1104d20da38e88d.
Benchmark independent from correctness gate; identical previously
prepared private native 1/32-run seeds, same full write/fences+final drain.
