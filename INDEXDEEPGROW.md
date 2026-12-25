# Experimental root promotion and depth-two I30 leaf split

Journal kinds 31 (resident internal root promotion) and 32 (depth-two
allocated leaf split). These extend the bounded kind17/18 growth
prototype, without claiming general NTFS B-tree support.

A genuinely full direct leaf whose median separator cannot fit in the
resident root FILE record can trigger a structural root promotion.
The old entire tree and live references must pass ordered validation,
all allocated node bits must be reachable exactly once, and old leaves
must be one level below the root. The triggering create name must be
absent and need more entry space than the selected leaf has.
The driver proves the regular leaf split would exceed the parent FILE's
capacity by trying its root/runlist changes in discarded scratch only.
A free physical cluster and an initialized free MFT record are required.
The first existing root separator must have a bounded supported name,
ensuring the independent old-tree recovery selector is always valid.

Root promotion kind31:
- move the exact original internal resident-root entries (including
  child VCNs and terminal child) to a fresh allocated INDX internal node;
- replace the resident root with one terminal child pointing to its
  appended VCN;
- append one valid signed mapping pair to the nonresident
  INDEX_ALLOCATION, increase allocated/data/initialized size equally,
  and set the one I30 resident bitmap bit and one volume bitmap bit.

The original leaf keys, file records, old child pointers and file
contents are preserved. The new root opens one extra depth level;
no arbitrary internal-node splitting or root directory modification.

Depth-two split kind32:
- full old leaf's deterministic byte-balanced median moves to the
  allocated internal parent as a new separator;
- old leaf remains left child; existing upper-bound separator/terminal
  now points to the new appended right-leaf VCN;
- new leaf contains exact right suffix/terminal, old leaf shrinks,
  both remain nonempty with room for any bounded creator name;
- allocated-node bitmap and mapping grow by one cluster, using the
  original parent FILE record and preserving its resident root.

The full old tree is validated, selected leaf's exact ancestor VCN and
physical address are independently derived, and both old leaf and
internal parent must be uniquely owned by the directory's named I30
allocation. New candidate must have a clear volume bitmap bit and no
active physical owner. All dirty/MFT/volume-bitmap ownership and
distinctness checks are reused. All active MFT attribute runs,
including named streams and BadClus, are audited.

Both kinds require 512-byte sectors, 4KiB clusters/INDX, 1KiB FILE
records, bounded volume, all index blocks fully allocated/initialized,
resident index bitmap and no holes or attr-list layouts. Up to 32 nodes
are allowed (or less if mapping pairs/bitmap/FILE/internal node capacity
runs out). The old internal parent must have space for another separator;
higher-depth splitting is unsupported.

Journal plans and barriers:
- kind31: `[dirty,new internal INDX,volume bitmap,parent FILE]`;
  initialize and flush new INDX, reserve+flush volume allocation,
  publish+flush parent FILE.
- kind32: `[dirty,new leaf,volume bitmap,parent FILE,old leaf,internal parent INDX]`;
  new leaf initialized before volume bitmap reservation, then parent
  FILE append mapping/I30 bitmap, old leaf shrink, finally internal
  parent pointer publication. Each write is durable before the next.
  The temporarily allocated but not-yet-reachable new VCN exists only
  while the custom volume dirty marker and PREPARED transaction remain
  durable. No CLEAN state can publish it without its parent reference.

COMMITTED follows all target barriers, then original dirty block and
CLEAN. Undo reverses target order: remove internal parent reference,
restore old leaf, restore parent FILE mapping/bitmap, then free volume
allocation and restore old free-cluster bytes. All phases individually
flush, then dirty-last. Recovery verifies complete old/new payloads
and only logged old/new current bytes, independently re-walks the
old resident root/median leaf with overlays for all touched blocks,
rederives ancestor mapping and reconstructs exact mutations. The
six-block recovery workspace uses 56 KiB, under the existing 64 KiB
kernel allocation limit. No native mount before custom recovery.
Root promotion and leaf split are separate structural transactions;
a later create may fail without undoing completed valid structure.

`make index-deepgrow-test`: private regular synthetic images only,
actual QEMU kernel VFS operations and stock ntfs3 remount, independent
raw whole-image oracle, injected actual write failures and abrupt guest
power cuts. This remains an experimental RW prototype; never use on
important or real volumes.

Verified on actual Arch 7.3.8 QEMU guests:
- 89-file baseline had a resident internal root FILE used 952/1024
  with 4 direct leaves and 3 separators. Next create triggered root
  promotion and depth2 leaf split; 170 files including 30 left-prefix
  additions forced nonterminal split. Independent recursive ordered
  membership and all 9 node bitmap bits, clean Rust reopen and native
  ntfs3 remount pass.
- 128MiB native-prepared larger fixture: 500 files, 28 allocated nodes
  and exact complete tree+bitmap reachability, native readback. At the
  configured 32-node limit, 575 files all accessible; next creation
  returns ENOSPC, complete image and journal remain byte-identical.
- All 38 actual serial write-fault ordinals (16 root promotion, 22
  depth2 split) with abrupt guest process stop, independent exact raw
  old/new metadata+whole-image reconstruction and stock remount.
  Six interrupted reverse rollbacks; mixed-sector torn FILE/INDX/
  bitmap cases fully recover. CRC-valid forged physical targets
  refused; candidate, old leaf and internal parent crosslinks refused
  byte-identically.
- Full integrated Rust host tests 61/61 including 216 additional
  modeled write/flush cut/tear scenarios; full RO QEMU/hash baseline,
  earlier kind18 split full regression and actual 1200-file native
  multilevel tree regression all PASS. No parser undefined panic or
  unwrap-failure symbols. Actual root/deep recovery plus stack
  inspection confirmed bounded frames.
