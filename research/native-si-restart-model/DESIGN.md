# Minimum native metadata transaction and restart model

## Qualification boundary

Read [#73 SI design](../standard-native-si/DESIGN.md),
[#75 reference](../standard-native-reference/README.md),
[#76 codec](../native-lfs-wire/README.md),
[#77 placement](../native-lfs-placement/README.md),
[#78 lifecycle](../native-lfs-lifecycle/README.md),
[#79 budget](../native-lfs-fresh-budget/README.md) and
[#94 architecture audit](../standard-native-pin-budget/README.md).
The native reference is 512 B clusters and active v1.1 dual roots with
different retained histories, not the target 4 KiB cluster profile.
Static native RSTR/RCRD, client chain, open-attribute and 40/64-byte SI
action shapes are evidence. There is NO qualified native bootstrap,
Commit/Forget/CLR interpretation, tail/promotion/dual-RSTR producer
ordering, retirement, close or Windows restart/replay guarantee.
A latest-RSTR field or empty transaction table is not commit authority.

Implement only **one bounded, same-size timestamp-only SI action**
in memory, using existing native codec and placement arithmetic.
4 KiB cluster, 512-byte USA stride, FILE 64 sequence 1 (1024 B) in the
first slot of a 4096 B MFT group, MFT VCN 16 -> LCN 20 in the
#73 enrolled profile, SI offset 56/24-byte resident header,
48-byte value, modification/change tick pair at FILE byte 88.
Use the 40-byte equal-length SI suffix, unmodified remainder in both
directions, old/new FILE header LSN and new USA generation. Native LFS
action 7/7, MFT DATA slot 24, one target LCN, target_blocks=2 as the
existing #76 shape test. A stand-alone candidate RCRD wire page can be
formed with one record, but geometry/serialization does NOT establish
publication or safe reuse. Predecessor LSN and client/transaction IDs
are synthetic fixture operands, not discovered on-disk authority.
No RSTR producer or invented native decision/Forget record.

The synthetic FILE/group is not a mountable filesystem and contains no
user DATA. SI-only is not current ordinary Standard's SI/FN/INDX pair
semantic equivalent. Later full native transaction must also handle
selected name/index duplicate, USN/mirror obligations where required.

## Abstract persistence contract (not native LFS semantics)

A complete independently trusted original group supplied by the
synthetic fixture; reconstruct exact new group from bounded validated
action and trusted original. Neither guarantee is automatically obtained
on a dirty real mount. The *model only* has an abstract decision/
reachability token (full transaction identity) whose persistence is
external to the codec. The token is NOT bytes on the native journal,
not private on-disk WAL or a knob permitted in kernel. It means complete
intent record and actual native-recoverable transaction decision already
reachable. Those facts need verified native producer/restart walker.
Damaged or incomplete intent with token fails closed.

1. Exact bound old actual group + validated record/coordinates + prior
   required ordinary DATA durable (abstract precondition; no DATA model).
   Real implementation must reserve future log space, both old root
   histories retained.
2. Actual intent persistence checked. No home update/ack.
3. Decision/reachable native history persistence checked, after 2.
   No guessed Commit/Forget interpretation. No home until both 2 and 3
   have verified completion, fence and errseq.
4. Materialize whole native checked home FILE group, wait actual completion
   and checked fence, verify exact successor and lifetime/errseq.
   ACK only after 2, 3, 4 and DATA prerequisite. Errors poison runtime,
   never reuse or mark clean. Log remains retained.
5. Restart re-observes abstract durable decisions and actual bytes, not
   the volatile success bit. If not published and home exactly old,
   return old; if home changed without decision, refuse. If complete
   valid intent + matching reachable decision, replay exact postimage
   idempotently; if already new, no repair. Permit only actual sectors
   exactly either old or candidate after, preserve bystanders.
   Other bytes outside the exact allowed sector alternatives, identity mismatch or absent evidence refuse. A flipped byte can coincidentally produce the exact alternative USA trailer sector; that is inherently indistinguishable within this model, and is not universal corruption detection.
   No native close, discarding either root or advancing frontier.

Fault model: arrays in memory, not device images. A cut may persist
any subset of eight 512 B sectors of a submitted complete 4096 B page;
no write elsewhere; acknowledged successful flush makes preceding bytes
durable. Assumes atomic 512 B sectors for this model (not drive
capability) and exact known before bytes; arbitrary tearing/corruption
or missing trusted baseline is outside proof and refused rather than
silently repaired. EIO/failed flush/errseq may still leave bytes
persisted; runtime cannot ACK but restart may find complete decided
outcome and redo it. Repeated recovery interruption is a new subset
of same intended group sectors. No actual power cuts, media writes or replay.

Optimization opportunity conditional: combine intent and decision into
one persistence epoch only if **actual native reachability** proves
every durable decision has complete stable log, including a cut in
the middle. A token with partial intent rejects; no inference from
one fence or USA. ACK still requires checked home + DATA. Existing
#88 ordinary successful overwrite has different semantics (dirty
refusal), already one shared metadata fence/fsync + dual guards/session.
Conservative native WAL can cost MORE; fewer phases than a naive WAL
aren't stock throughput proof. No promised flush-count improvement or
deferred-home ACK substituted for current contract.

## Integration plan, gated and NOT implemented

A. Keep #76/#77 codecs pure, #78 root graph and #79 all-phases escrow.
Independent producer specification and lawful target-profile native
open/init/checkpoint/close reference required before kernel writer/replay.
Verify client registration/epoch geometry, complete record links and
decision semantics, real tail/dual-root durable reachability, FILE LSN
and USN, checkpoint retention/restart, dirty-volume primary/mirror.
No all-FF bootstrap or old-RSTR selection based on greater LSN.
B. Rust owns typed PreparedNativeTxn binding authorized FILE ref,
actual MFT stream/VCN/LCN, record/value coordinates, immutable exact
old/new wire, permitted mutation set, LSN/USA policy, complete open
attribute and predecessor link and prospective record/placement;
both-root dependency manifest, no retirement capability. No C mutable
alias; bounded FFI views per phase. Expand to current
SI/FN/INDX plus log/volume mirror only after independent proofs.
C. C controls existing locked actual cohort/scope and predecessor,
mapping/identity and DATA completion, then checked native producer
sink(s) and completion/fences with original errseq and fail-latch.
Rust transitions only on checked actual observations. Once native
decision/reachability established, existing coherent home sink and
checked actual before/successor checks retain all transport semantics.
No writable media enablement from typed format or private candidate;
preserve #93 lease and independent full decoded shadow, exact raw
full image including log/guards/bystanders.
D. Separate read-only restart qualification: complete actual
image/root/replica dependency graph, decode and validate exact
transaction state and operation authority, reconstruct old/new full
bystander-aware home including torn/USA rules, refuse unsupported
log/unknown or mismatched dependencies. Resolve how trusted
whole-group equality is established after a crash without RAM.
Native recovery of foreign or partial FILE is not demoed by this
model. No home write, log clear or filesystem exposure before genuine
native recovery and guard/close protocol verified.
E. Only after A–D, explicit synthetic cloud module, independent
actual native parser and exact native full-image/clean-reopen oracle,
actual existing I/O fault semantics and separately approved isolated
qualification. Compare equivalent workloads/guarantees to compiled-wave
and ntfs3; measure actual flush/sector counts and avoid changing ACK
for speed. Current defaults untouched. Dirty refusal is not recovery;
no real media or generalized Windows claim.
