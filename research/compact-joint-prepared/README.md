# A bounded synchronous proposal that travels into the actual publisher

This is a research path on the same compact joint H/D/C + native layout
format, not a second WAL or a userspace emulation of fsync. For an eligible
full-page O_DSYNC operation of one or two pages the kernel captures user
bytes, takes the existing inode, invalidate and mount locks, settles previous
writeback/errors and verifies native identity. Before accepting a dirty page
it asks a bounded planner whether BOTH actual NTFS FILE records can
represent the proposed S ownership change. Capacity alone diverts the call
to the fixed full-DATA WAL. Other errors are not invitations to keep writing.

The candidate may return no more existing pages to their original extents
than the application is changing; the tested maximum is two 4 KiB pages.
Every one of these preserved bytes is read from its selected physical owner
and checked against its earlier acknowledged page checksum. The common S
publication code verifies the proposed mask and the content and layout
generations under the same retained write lock and runs its original native
and checksum checks. A successful direct S does not manufacture pagecache
writeback to get to that same publisher. O_RDWR still uses ordinary buffered
writeback. This is bounded single-target research, not a new default.

The unmodified planner header is from 15ac7ba7826e7e9d649b02e79fcc179250af9ebc.
The independent Python oracle separately builds both actual native FILEs.

## Ordinary guest verification

On one actual O_DSYNC file, 35 sequentially acknowledged calls did 30 S
and 5 F, including multiple transitions back to S; a total of 30 extra
pages was preserved. A second descriptor read the visible bytes immediately
and after cache eviction. A cold RoadNTFS mount and a separate stock ntfs3
mount then read the result. Physical target and reserve pages, actual native
MFT records, the allocation bitmap and all bystanders were independently
checked against the starting 128 MiB regular-file seed. The private control
area was excluded from the raw independent byte comparison but its selected
H/D/C replicas, generations, checksums and final ownership were checked.
Target SHA256 e8a3c1a001ec3fbc3efde8a5602dbb26be53adfe825266558556b1663d9cf43d.
No device-loss, general arbitrary-media, or native-performance claim.
