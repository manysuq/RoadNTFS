# Read-only listed directory and FILE_NAME attributes

Directory `$I30` streams may be projected across bounded attribute-list extension records; the selected entries validate exact type, name, attribute ID, base reference, sequence and VCN continuity. Both root and non-root directories may reference extension records. The bitmap may be nonresident. Exact FILE_NAME checks used during lookup may read extension records. Listed root requires read-only mount; listed inodes remain unsupported by the strict mutation parser. All list/record/index scratch is bounded.

`scripts/dirlist-test.py` uses disposable images and QEMU: moved I30 streams and nonresident list, root directory with moved I30 streams, split I30 allocation and moved FILE_NAME attribute. Native ntfsls/ntfscat cross-check and stock ntfs3 guest compare 180 names and contents; stale directory/FILE_NAME references are rejected. The separate listed-root writable clone refuses writable mount with unchanged hash.
