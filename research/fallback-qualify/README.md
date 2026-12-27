# Re-open native ownership before reusing a fixed-target plan

A queued physical address can survive a mapping exchange, while the actual logical target has moved. Checking the LCN alone also fails after two exchanges return to the original address. This is a read-only admission component, not a second journal and not a mixed-mode write implementation.

The fixture captures (stable layout epoch, FILE record, NTFS sequence, logical 4 KiB offset, length, physical address) before an actual VFS swap. After that swap it reads the selected CLEAN replica from disk, independently opens the current native DATA stream, rechecks single ownership and allocation, and re-derives the mapping from the logical offset. Checks run under the fixture's exclusive write order, not against an unvalidated userspace generation. Before reusing a pre-captured ticket the epoch, logical identity and physical destination must all match. An old generation is stale even when the new physical address is identical. A caller cannot turn a stale address into a valid plan just by substituting the current generation.

Run `python3 research/fallback-qualify/capture_guest.py` with the same signed kernel/QEMU/tool environment as the ownership-swap gate. An isolated disposable module, one synthetic 128 MiB regular image per layout, no host device mounted. Actual 7.3.8 guest passes with both shared and split native MFT groups:
* Two successive real 16 MiB pwrite/fsync calls per layout; four delayed old plans rejected, four relabeled stale addresses rejected. Newly captured plans agreed with independent native extents.
* The original plan was still rejected after two exchanges restored its exact address (both layouts).
* Actual sectors were 32,824 or 32,832 per 16 MiB respectively, unchanged from earlier qualification. Independent full native file, physical MFT groups, bystanders, original seed and allocation bitmap checks passed.
* No time/speed claim, no writable legacy coexistence, native Windows recovery or general claim about the existing fixed WAL. The live Rust helper does a deliberately conservative full ownership proof; performance is not qualified.

A future shared ledger must issue this layout generation from validated durable evidence, exclude foreign writers and freeze/serialize admitted operations across both protocols. A ticket confers no independent authority to write or recover.
