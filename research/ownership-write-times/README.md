# Does an acknowledged ordinary write change native NTFS times?

Two independently booted QEMU guests start from identical copies of one newly formatted regular NTFS image. Each calls ordinary 8 KiB pwrite and fsync twice at different file offsets on a fixed 16 MiB file; the disposable guest wall clock is set before each operation, 600 seconds apart. No file timestamp is set explicitly. This is a functional observation, not a latency test.

| Path | Immediately after each pwrite | After fsync and clean stock read-only remount | Host verification |
|---|---|---|---|
| #39 experimental buffered ownership | mtime and ctime stay at their original values | Still the original mtime and ctime; new DATA correct | Direct native $STANDARD_INFORMATION has both old timestamps |
| Stock ntfs3 | Both advance, first to 1,900,000,000 seconds and then to 1,900,000,600 | Second write's timestamps retained; new DATA correct | Native SI agrees with stock fstat to actual 100-ns precision |

[Raw before/after wall, fstat, native SI](ordinary.json). The stock baseline and both complete file contents were verified independently. Correctly preserving FILE records apart from the DATA runlist is not complete ordinary write semantic equivalence: content updates need associated SI changes. Experiments reporting only DATA durability and allocation do **not** establish that parity. No power-loss scenario, metadata change, or timestamp fix is claimed in this observation.

A follow-up should capture VFS content modification times and carry the selected values in the same data/ownership transaction through checkpoint and cold native handoff. A hidden additional native HOME write merely to make fstat look correct is not an adequate fix.
