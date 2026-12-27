# Positive native-view checks, wire revision 5

On a read-only clean sparse-ownership image independently handed off through native ntfs3, decoded both actual native FILE records (including USA fixups and runlists), verified reciprocal physical ownership at every VCN, then mapped all 16,378 overlapping 1–4 page spans. Only VCNs 2999,3000 are on the alternative twin after two changes; for VCN 2999 the actual target cluster is 7200, whereas epoch parity alone suggests reserved cluster 19895. Image digest unchanged. See actual-positive.json and native_view_probe.py. This does **not** make an older decoder accept the partial image.

The split-MFT ordinary Linux 7.3.8 QEMU run for revision 5 passed all three existing read/write sequences: 184/448/592 submitted 512-byte sectors respectively, including repeated F rings, cold RoadNTFS and complete read-only native targets and reservation. Each final F decision physically contained the expected current entire-file owner mask, including after both previous S slots were replaced. No extra block was needed. This stage uses the existing *whole-file* S writer; real buffered partial S/F integration is a separate branch.

Do not infer a storage-speed ratio from submitted sectors, or general sudden-power-loss qualification from these clean runs.
