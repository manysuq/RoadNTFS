# Later staged-metadata interlocks

Base: 9264068. Actual isolated QEMU VM; strict journal deferred mode. Source code is unchanged in this proof commit.

Seven successful staged-data-to-metadata cuts cover allocated separator resize/rename (37/38), root/allocated separator deletion (41/42), native-index nonresident unlink of one- and two-cluster files (43), and directory cross-parent move (45). Each successful case authenticates the preceding on-disk COMMITTED transaction header and old/new payload CRCs, observes CLEAN at generation +5, reconstructs the physical image independently, normalizes only allowed fields, verifies the entire image and reopens via stock ntfs3 read-only.

Three real block-target write failures during deferred DATA drain prevent the requested metadata transaction (separator delete, indexed nonresident unlink, directory move). The image contains only the DATA PREPARED transaction; exact old full-image recovery and independent native read-only state pass. Active MFT initialization conflicts are rejected while staging is pending: four rejected option combinations, unchanged record counters and byte-identical whole image before the cut.

All original synthetic fixture images remain unchanged. No host device or module action.
