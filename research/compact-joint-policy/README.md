# Ordinary native capacity routing, one target and one ledger

The opt-in lab module built in this directory puts an admission mutex around
the compact VFS writer and both incoming routes. For an eligible one/two-page
synchronous overwrite it waits for previous buffered writes/errors, checks
the current native mapping and both current FILE records, and tentatively
builds the exact proposed pair. Only inability to represent the *new* compact
S layout reroutes to full-data F. An invalid current mapping, a prior writeback
error, or ordinary I/O error is not an excuse to choose another backend. A
subsequent representable write can immediately return to S. Narrow unaligned
writes take the checked F RMW path instead. A pending layout is never changed
by an F operation behind its selection/checksum.

Pinned 7.3.8 guest, prepared 128 MiB regular synthetic native NTFS image,
16 MiB target, 256 KiB scratch, 88 KiB control; split native MFT. One
O_DSYNC file descriptor did 27 8 KiB pwrite+fsync operations. The independent
native two-record builder predicted 15 S, 8 F, 4 S; every admission log entry
and family ACK matched. Full logical refault, unmount and a completely fresh
RoadNTFS mount followed. Physical selected pages, primary FILE records, bitmap
and unrelated bytes outside the control file; latest D generation, owner map
and checksum for the whole target; and both complete files in stock ntfs3 RO
were checked. The target SHA256 was
5657b654c331e07bafaac5f184e08f9abfc8e9853cd994b025bf9900f86c3050.
This is a positive, ordinary closed-state test. It is not a timing comparison,
interrupt-recovery test, an extension/allocator, or support for arbitrary NTFS
volumes. Selection+execution currently re-checks some work; failures are not
silently discarded. Do not mount the prototype on actual user storage.
