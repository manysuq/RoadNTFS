# Experimental bounded internal I30 separator unlink

Kinds 41 and 42 remove a closed ordinary resident regular file represented by
an internal directory index separator. Kind 41 mutates the resident internal
INDEX_ROOT in its parent FILE, kind 42 an allocated internal INDX node.
Neither operation balances a tree, merges nodes, changes index allocation,
or supports directory/hardlink/nonresident victim deletion.

The implementation independently follows the target's left child and then
rightmost descendants to the nonempty predecessor leaf, validates the
entire old tree/bounds/references, and refuses removal if that leaf would
become empty. It requires the predecessor's exact corresponding FILE_NAME key,
including duplicated size/flags/timestamps, to match the old leaf entry exactly once;
the predecessor FILE number, sequence, and data do not change. The target
separator entry's child VCN is preserved as the predecessor key replaces it.
The ordinary victim's closed inode, single link, and retired-MFT exclusion
follow the existing unlink rules.

Five independently owned distinct 4 KiB blocks form a v3 transaction plan:

1. MFT record 3 native dirty marker.
2. Old predecessor leaf (remove one key and preserve USA).
3. Internal separator (replace one key and preserve child VCN and USA).
4. Victim FILE record (retire flags, link count, sequence).
5. MFT bitmap (clear exactly one bit).

Every changed block has a strict active-attribute ownership proof, including
all named streams and free/in-use bitmap consistency. PREPARED payloads contain
complete old and new blocks with checksums, and recovery re-routes using OLD
images even if a live target is torn; it reconstructs the exact authorized
mutation independently, including target/parent sequence, old predecessor,
separator key and child, victim retirement and bitmap update. Forward writes
flush in plan order; rollback restores affected targets in reverse order while
the volume remains native-dirty until the journal state is safe. Unknown or
inconsistent old/new records, physical aliases, ambiguous references, unproven
ownership, stale duplicate keys, and insufficient predecessor leaf occupancy
fail closed. No native Windows journal interoperability or general B-tree
rebalance is claimed. Keep read-only default; test synthetic images only.

The test entry point is `make index-sepdelete-test` (QEMU, no host module
load). It independently parses native-compatible FILE/INDX, $MFT bitmap,
old/new log images, and checks each fault cut and reverse rollback. The guest
also confirms a retained open predecessor reads/writes by the same inode,
target is absent and can be recreated with a different inode, and stock ntfs3
can remount the clean image with the exact expected namespace and data.
