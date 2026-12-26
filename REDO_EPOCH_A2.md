# A2 actual distinct-owner group certificate (explicit experimental flag)

Based on proven A1 eeb1b7d plus discrete warm-recovery guard 3b2aaaa.
No change to the v3 record/certificate/tail format, two commit durability
barriers, whole-epoch retirement, immutable snapshot or earlier v2/undo
paths. Same-owner aligned disjoint pair default A1 preserved. New option
`experimental_redo_epoch_multiowner` requires v3 async epoch+group policy,
refuses another live SB with differing option and online reconfigure.
Only synchronous, aligned, complete existing initialized ordinary DATA
blocks, same original caller process/credentials/flags/ioprio, strictly
two requests initially. No partial RMW across group, growth, metadata
mutation, arbitrary queue or new native allocation path.

Distinct regular inodes of same mount allowed equal logical offset
but all physical targets disjoint. Two original synchronous callers
retain file/inode references and captured bytes. Standard exported
lock_two_nondirectories/unlock_two_nondirectories before mount serializer,
standard filemap_invalidate_lock_two/unlock_two if distinct. No N-lock
nesting. Full-ring wait releases mount serializer before invalidate
locks/RMW, snapshot worker no inode refs. Fixed mapping cannot mutate in
redo mode. Independently validate each current size, owner sequence and
full map/allocation ownership under both inode/mount locks. Initialized
single scratch pair reused serially. Exact separate Rust FFI logical→
physical replans compare both C plans; all-group physical alias rejected.
Same owner still identical sequence and disjoint logical range.
Publication count after one durable certificate for both members, no
split retry after persistence attempt. Mark both distinct mappings error
and mount latch on attempted EIO; both original FDs receive proper
whole count or error. Multiowner group statistic, not inferred pairing.

Recovery: generalized v3 reads every complete certificate/member, checks
same-owner sequence/ranges and all-target physical alias, and independent
native owner/sequence/map/bitmap proof before **any** home replay and
the new recovery-only log flush. New A2-capable binary can recover
pending cross-owner v3 even if multiowner admission flag off (actual
tested). Old A1 rejects pending cross-owner through its old same-owner
constraint; do not switch binaries with pending new groups. After exact
clean drain/normal native handoff, ordinary v3 slot retirement format
unchanged. No old binary pending guest test claimed. No physical power
loss, Windows native LogFile or production support claim.

## Actual evidence

Full parser/model regression **142 passed, 2 historical ignored**,
new independent cross-owner same-offset 21 persistence cuts,
same-owner different seq and cross-owner physical alias pre-I/O error,
warning-free Kbuild/MODPOST/BTF kernel7.3.8-arch1-1.
Normal module sha256
ed304315da11196f8b6e8a4996330bcc5842abf8dd19a52edc6293d1208a32e9
retained tmp/binaries/multiowner-normal-candidate.ko.
Only guarded QEMU private regular images; never host module, actual
device/data, mounts/settings/sudo.

Native ntfs3 prepared two ordinary 128KiB files in each cloned seed:
target /frag-write.bin MFT36 seq1 and /second-write.bin MFT79 seq1.
Target 1/32 physical runs, second one run, exact independent ntfsinfo/
ntfscluster/physical bytes. Seeds retained:
tmp/redo-multiowner-suite-r2skah6q/seed-1/volume.img
SHA ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027;
seed-32/volume.img
SHA 45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e.
Both original predecessor seeds SHA unchanged. Actual A2 proof on
fragmented target seed32, exact global raw bytes outside permitted
DATA/journal ranges, same native maps and allocation bitmaps.

MULTIOWNER_SUITE=PASS
tmp/redo-multiowner-suite-r2skah6q, tmp/redo-multiowner-suite.log
- option errors (epoch/group required, active differing admission
  mode/refuse online reconfigure), exact clean native handoff.
- distinct-owner same logical offset 2×32KiB pwrite(O_DSYNC) and each
  fsync/syncfs both ACK, one actual certificate binding both members,
  raw old home before abrupt cut, exact native NEW after recovery
  with admission flag off.
- second member payload WRITE EIO and marker WRITE EIO: both callers
  EIO, no valid certificate or changed home; native OLD.
- actual postflush EIO: two distinct payload phases complete,
  one successful payload flush, sole group marker WRITE, second
  flush EIO in guest block trace. Both syscall EIO, complete unacked
  valid group and raw old, native NEW after replay. No partial accepted.
- after both ACK selected target home WRITE EIO: exactly15 modified
  blocks and one old among16 targets; tail still old, both exact NEW
  after native read. Tail WRITE EIO:16 new blocks but whole old tail
  retained, exact replay.
- 16 actual reverse-argument-order pair groups /32 durable records
  wrap, both exact payloads, native clean.
- four simultaneous original requests (two disjoint ranges per owner)
  for eight rounds with reversed thread creation order; all32 complete
  and durable, actually5 cross-owner groups, exact final native bytes.
  Kernel configured CONFIG_LOCKDEP_SUPPORT only, no runtime lockdep
  coverage claim; actual guest liveness/stress pass and standard
  exported VFS lock helpers.
- A1-only admission distinct-owner concurrent requests both singleton,
  actual group count absent, final exact data/native clean.

Next benchmark same actual two-owner 32KiB O_DSYNC pair + per-caller
fsync/syncfs, prepared seeds 1/32, flag off v3 singleton / A2 group /
native, identical timings/readback and complete drain. No performance
claim before matched measurement. Peer A1b bundle completion can merge
after independent proof; A3 bounded FIFO multi-owner queue should avoid
arbitrary N nested inode locks, use fixed-map preflight and original
caller lifetimes. Explicit buffered mode remains separate semantics.
