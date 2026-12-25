# Experimental internal resident-root separator resize/rename

Journal kinds 27 (size/data/time changes) and 28 (bounded name change)
support ordinary single-link resident files that have become separator
keys in a resident internal I30 root (for example after splitting a
leaf). The operation is deliberately not separator deletion, allocated
internal-node mutation, nonresident data, directory rename, or key
rotation/rebalancing.

The complete old tree is traversed in strict volume-upcase in-order,
including all children, internal keys and live FILE_NAME/sequence
references. The mutation is allowed only if its exact old duplicate
key and reference are found in the resident internal root. For rename,
the new key must be strictly greater than the immediate preceding key
(including the maximum of the left subtree) and strictly less than the
immediate succeeding key (including the minimum of the right subtree).
The check visits the entire tree even after matching the old key.
This prevents changing any leaf routing or child relation.

Resize follows the existing bounded resident DATA semantics: preserve
unmodified data, zero-fill extension gaps, write the requested bytes
or truncate, update SI/FN sizes/times and exactly replace the duplicate
key in the resident internal root. Rename changes the name/change time,
preserves file data and inode identity, changes the root entry's key
length and used/allocated root sizes only if the parent's FILE record
can hold it, and preserves its child VCN. Other parent/target attributes,
separator keys, children and all INDX blocks are unchanged.

Journal plans are `[dirty MFT3, target FILE, parent FILE]`. Exact
physical MFT ownership and allocation proof is required for every block.
Each target is written/flush-durable before COMMITTED, then dirty-clear
and CLEAN. PREPARED reverses parent then target before clearing dirty.
Recovery uses both exact logged images and old-record overlays to
independently re-route the old separator, prove new-name subtree bounds,
and reconstruct the exact old/new mutation. No arbitrary journal target
or unknown current bytes accepted. Native mount only after custom
recovery. Experimental prototype; never use on important volumes.

Verified Arch 7.3.8 QEMU:
- 39 actual files triggering leaf split; item18 becomes root separator.
  Actual pwrite grow+zero gap, shrink, zero-extend, O_TRUNC, restore
  contents; longer/shorter in-bounds rename keeps inode and data, clean
  Rust reopen and stock ntfs3 remount all entries.
- 26 actual write-fault ordinals (13 resize/13 rename) and abrupt VM
  cuts with independent exact whole-block target+root key reconstruction,
  all other bytes unchanged, native remount, two interrupted reverse
  rollbacks and mixed-sector FILE rollback.
- Below-predecessor, above-successor, separator deletion, mismatched
  duplicate key and CRC-valid forged physical leaf target all refused
  with entire image/journal byte-identical.
- Full integrated Rust tests 59/59 including 156 added simulated
  write/flush cut/tear scenarios; full baseline RO QEMU/hash PASS.
