# Verified clean cross-family path

Linux 7.3.8, QEMU virtio 512-byte logical / 4 KiB physical, cache=none, fresh 128 MiB regular file, 16 MiB target and preallocated hidden reservation in separate MFT groups. Existing driver checks remain active.

| Final action on mount | Actual selector | Native mapping generation | Full logical target SHA-256 prefix |
| -- | -- | -- | -- |
| Buffered S, VCNs 17 & 3000 | seq 3, attempt 1 | 1 | c7f91125979a87d3 |
| Three F writes, incl. 2998..3001 crossing the two actual native twins | seq 12, attempt 4 | 1 | 00e55d26b955f194 |
| Buffered S, VCNs 17 & 2999 | seq 15, attempt 5 | 2 | e1ee466b7e37b570 |

Physical control bytes show that **both** descriptor banks held F records with the same correct fragmented owner mask before the final S. Checked unmount and a fresh cold read for every stage (no image writes); final read-only stock ntfs3 returned the complete target **and** reservation byte-for-byte, also without changing the image digest. Independent native FILE encoding, allocation bitmap, full physical seed ranges and untouched image bytes match; normal guest reports no I/O error.

These figures have no power-loss or throughput implication. The same-mount dispatcher and automatic fallback are separate follow-on experiments until independently verified.

## Same mounted kernel instance and retained application handles

The live transition qualification subsequently passed on split MFT geometry: two buffered S transactions and four F transactions in one mount, including a mixed-native-extent F immediately following unsynced S, and another F immediately following an fsync-acknowledged but not yet homed S. Both paths emitted an actual synchronous native drain before F (epochs 1, 2). Six real attempts completed, retained FD/refault checks matched, cold RoadNTFS changed no bytes, stock ntfs3 read the entire target and reservation. Final target SHA-256 prefix f3195c2b0bafdb03. Experimental family selection here is explicit by O_DSYNC/ordinary handle, not automatic. See LIVE.md. Still not power-loss qualification.

## Automatic capacity-aware synchronous policy

The 19-call split-MFT ordinary gate also passed. On one unchanged O_DSYNC FD: fifteen S decisions; F at VCN 31 and 33 when a new island would exceed the 32-run admitted FILE representation; S again at VCN 2 when neighboring islands merge, and at 35. All 19 acknowledged paths matched the independent native FILE encoder, including checking both complete owner records, not just a run count. Cold RoadNTFS and read-only stock ntfs3 returned exact full data and scratch ($Bitmap and unrelated regions unchanged). Final target SHA-256 prefix d78518f14e656dd8. The kernel refused to treat an unrelated previous error as policy fallback; this ordinary test did not inject such an error.
