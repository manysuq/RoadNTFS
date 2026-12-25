# Deferred data vs later allocation and hardlinks

Base 0488c08. All testing uses isolated QEMU guests with regular temporary synthetic NTFS images.

Found a side effect on a rejected operation: ftruncate on a multiply linked allocated inode returned EOPNOTSUPP but the per-geometry resize helper had already drained the pending DATA window before the Rust one-FILE_NAME identity proof. The actual original VM case returned the expected error and all guest checks passed, but the externally inspected image SHA differed. The VFS now refuses a size-changing transaction when i_nlink != 1 before calling any resize helper. Equal-size truncate remains a no-op; ordinary in-place resident and nonresident writes use their own paths. The guard does not change the Rust checks or replay.

The strict deferred journal tests stage two writes into the actual same physical mapping before bulk growth or changing a second hardlink. For remove, the write is made through the alias, which is unlinked while its file descriptor remains open; source identity survives. Every successful case authenticates old/new CRCs in the preceding metadata COMMITTED slot, independently reconstructs actual old payload/metadata and checks the full normalized raw image, then mounts stock ntfs3 read-only and independently compares full data with ntfscat. For failure cases, a real block-target error during the prior DATA commit must prevent the later metadata operation, leave only DATA PREPARED and recover the exact original raw image.

Unsupported/no-op calls on linked files (equal-size, third link, shrink/grow truncate, extending pwrite) and the large 12-cluster mapping (equal-size, >49152 cap, unsupported link, open last-link unlink) must leave the *entire* image SHA identical despite staged bytes. The old stagingplus guard now uses the new bulk cap and no longer expects a valid 1..4-cluster single-link hardlink to fail.

Actual results: all 22 scenarios PASS (11 success, 5 prior DATA EIO, 6 untouched no-op/refusal proofs).
