# Larger logical NTFS sectors (RO)

Support BPB logical sector sizes 512/1024/2048/4096, power-of-two cluster
up to 65536, and MFT records no smaller than logical sector and no larger
than 4096. Native NTFS uses 512-byte USA stride even with a 4096 logical
sector (mkntfs-created 4 KiB MFT record has USA count 9). Existing checked
USA decode remains unchanged. Larger logical sector geometry is explicitly
RO-only; all experimental mount/recovery modes refuse EOPNOTSUPP before
any mutation. Overwrite proof has a second sector guard.

`RNTFS_CPUSET=4-5 python3 scripts/sector-test.py --sector 4096` (also 1024
and 2048). Real native mkntfs/ntfscp volumes; virtual virtio-blk device
uses matching logical AND physical block size, not merely a modified BPB.
Stock ntfscat and ntfsls independently check fixture payload and names;
same guest Rust and ntfs3 read full 255123-byte file, unaligned boundary
pread, mmap, exact 2000-byte payload, enumerate and look up all 80 indexed
names. Each sector size passed. Separate attached writable disposable
clone explicitly refused experimental overwrite with EOPNOTSUPP/no image
change. All original and attached data images unchanged, normal RO
regression and 18 unit tests PASS, parser.o no panic refs.

Integration: renamed previous rntfs_mft_listed accessor to
rntfs_requires_ro (listed MFT OR BPB logical sector!=512). Keep the C
guard after rntfs_open/recovery and before any journal or metadata path.
