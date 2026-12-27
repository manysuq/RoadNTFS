# A fixed DATA update does not change the native NTFS layout

The earlier #34 experiment used the user transaction generation to derive
the update-sequence number for both native primary FILE records. A fixed
overwrite did not move either file, but blindly incrementing that generation
nevertheless forced two native MFT records and a separate native-MFT fence.
This isolated positive experiment gives the logical durable generation
and the native layout generation independent meanings.

H and C carry the selected layout generation. D carries both selected and
checkpoint layout generations; the selected one advances exactly once for
an S remap and does not change on F. The current and proposed native records
are rebuilt and proved using the actual layout generation. For F, the two full
MFT-group byte strings must be identical. Their on-device bytes are checked
again after the full-data WAL and DATA HOME; no primary MFT write is issued.
A cursor still certifies each F before success. S's native builder and
checkpoint still update the FILE records when allocation changes. Cold mount
verifies clean H/D/C agreement, real metadata, ownership, and all selected
DATA. For this variant any unclosed session or cursor not caught up is
expressly refused; it is not a recovery upgrade.

The positive split-MFT guest exercised three S and five F writes (including
partial/cross-page/EOF) in two sessions, two clean remounts, and full native
read-only inspection. Layout advanced 0→1→2→3 while DATA advanced 0→8.
Independent encoding matched every byte of the final 128 MiB regular
synthetic image, including both actual FILE records, guard/MFT neighbors,
all 88 KiB of private control, bitmap, target and private reserve. Stock
ntfs3 independently read both files. This is not a result on real hardware.

positive.py --shared --fixed-only tests an unchanged native layout through
eight transactions, including exact page and partial-page updates.
paired.py is the nine-run joint/layout/stock 27×8 KiB pressure comparison;
only six replicated genesis pages differ between the two private format
seeds. It verifies the 19 S / 8 F decisions independently from native
FILE capacity, final records, both files, bitmap, clean H/D/C and all
per-request latencies. Timings are not asserted by the functional result.
