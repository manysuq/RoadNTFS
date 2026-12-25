# Experimental allocated internal I30 separator resize/rename

Journal kinds 37 (resident data size/time) and 38 (bounded rename) make
ordinary single-link resident files writable after root promotion moves
their separator keys into allocated internal INDX blocks. Existing
resident-root separator kinds 27/28 keep their unchanged ABI and scope.

The full old tree is validated in strict in-order traversal, all
child VCNs and bitmap bits and live FILE_NAME/sequence references
proved. The exact old key/reference must match in an allocated internal
node (not an ordinary leaf or resident root). Rename must remain
strictly between predecessor and successor across the complete in-order
tree, including the surrounding subtrees. Thus existing separator
child pointer and all leaf routing remain unchanged.

Resident DATA grow, zero-fill, shrink, truncate, pwrite, SI/FN sizes/time
and in-bounds name changes use the same validated semantics as the
existing separator path. The exact duplicate key in the internal INDX
is replaced, its USA sealed; if length changes, shift neighboring
entries safely, preserve its original child VCN and check space,
otherwise preserve header and padding. No allocated-node growth,
key rotation/deletion, file allocation or rebalance implied.

Journal plan: `[dirty MFT3, target FILE, allocated internal INDX]`.
Physical target FILE and internal node ownership and allocation must
be proved by the existing global streaming proof. Forward target
FILE then internal INDX writes each flush before durable COMMITTED;
PREPARED rollback restores INDX then FILE before original dirty state.
Recovery uses both exact logged images and old-record/old-INDX overlays,
independently re-routes the old separator and rechecks strict new-name
subtree bounds, reconstructs exact images and refuses unknown current
bytes or forged physical targets. Native mount only after custom
journal recovery; never use on important volumes.

Verified actual Arch 7.3.8 QEMU:
- 90-file native-prepared synthetic fixture, root promotion moved
  original median into an allocated internal INDX.
  pwrite grow+zero gap, shrink, zero extension, O_TRUNC, restore;
  longer/shorter strict in-bounds rename preserves inode/data,
  out-of-bounds and replacement/deletion refused. Rust reopen and
  stock ntfs3 remount all90 exact.
- 26 actual write-fault ordinals (13+13), abrupt QEMU stop, independent
  exact raw target FILE and internal duplicate key mutation preserving
  child VCN, native remount, two interrupted reverse rollbacks and
  mixed-sector FILE/INDX recovery.
- Duplicate key mismatch, physical internal-node crosslink, below/above
  bounds, separator deletion and CRC-valid forged leaf target refused
  with entire image/journal byte-identical.
- Full integrated Rust host tests 62/62 including 156 added simulated
  write/flush cut/tear scenarios; full RO QEMU/hash baseline PASS.
