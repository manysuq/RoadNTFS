# Native terminal records and restart reachability: observed contract gate

Follow-up to [#95 conditional SI model](../native-si-restart-model/README.md),
[#73–#79 native prerequisites](../native-lfs-fresh-budget/README.md).
**No native writer or decision/recovery model extension.** The missing
producer ordering is still not established. We strengthen the actual
read-only evidence rather than treating an invented Commit or a
decoded Forget as a durable native decision. No mount, actual replay,
disk modification, new device/VM, runtime change or benchmark.

## What was independently checked

Re-acquired only the previously qualified public synthetic archive
and public source revisions, checked SHA-256 against #73/#75/#77.
The archive is the independently authored sample with 512 B clusters
and 1 KiB FILE, not the target 4 KiB cluster profile. Native partition
and standalone LogFile match exactly as in #75. Read both into RAM;
separate public DFIR parser with recovery disabled, bounded LFS
reader plus #78 independent exact fragment/replica check. The new
Rust helper uses #76 wire codec to **decode and re-encode the actual
observed** Prepare/Forget records, preserving unknown bytes. Python
compares every complete 48-byte LFS header + payload returned on a
pipe. No native records synthesized; no raw/archive/parser/opaque
bytes or output images vendored or published.

| Result | Verified |
|---|---:|
| Raw-visible historical LFS records / actions | 791 / 779 |
| Explicit CommitTransaction (26) | **0** |
| PrepareTransaction (19) | 7 |
| ForgetTransaction (27) | 104 |
| Exact Rust + independent source record roundtrips | 111/111 (10,608 bytes) |
| Separate same-slot Forget backward chains, all reach prev=0 | 104 |
| Distinct preceding action members, no overlap between chains | 639 |
| Distinct opaque 8-byte Forget suffix patterns | 26 (20 all-zero cases out of 104) |
| Ordinary-file timestamp-only SI update + immediate Forget pairs | 10/10 |
| Current FILE header LSN equals update LSN and full SI suffix equals redo | 8/10 (two have later FILE LSN and neither suffix) |
| Previous-root-qualified SI pairs in checkpoint dirty page ranges | 4/4 (all home already exact redo/update LSN) |
| SI pairs in either root AFTER the analysis start | **0** |
| Active transaction-table reference in either root | **absent** |

[results.json](results.json) has exact numeric shapes, input hashes,
chain lengths, actual root coverage, SI LSN/coordinate and home
equality facts, plus pinned reader source anchors. No arbitrary
transaction completion or recovered disk outcomes inferred.

### Exact observed terminal shape

All 10 ordinary-file timestamp-only SI episodes are a single
UpdateResidentValue (7/7) with 64-byte equal-length SI suffix into
the sample's 72-byte SI. The update has zero previous and undo-next
LSNs, and its immediate next native record uses the same slot 24,
previous LSN equal to update, undo-next zero, redo operation 27,
undo operation 1 (CompensationLogRecord). It has a 40-byte client
payload with redo/undo offsets 40 and zero lengths, target attribute
slot 24, **zero LCNs**, target_blocks 2, target VCN 0. This observed
terminal has no home update payload. Unknown final eight client bytes
have 26 distinct patterns among all 104 Forget, so do not adopt some
copied pointer-looking bytes, assume they are universally zero or
interpret them as a commit timestamp. The 103 consistent typed
header shapes and one unusual ignored record/attribute offset
variant (127,31) are preserved by roundtrip, not normalized.

Every Forget in raw-visible history uses the **same table byte
offset 24**, yet each of the 104 exact backward chains reaches a
distinct prev=0 start; there are no shared predecessor actions.
Transaction slot number alone is not a transaction lifecycle
identity. The 7 observed Prepare records have payloads of 160 bytes
with 19/19 operations, two LCNs, equal 56-byte redo/undo and actual
previous/undo link fields. They are NOT the simple SI-only
transaction nor evidence to synthesize a Commit.

No explicit Commit is present in any raw-visible chain or either
retained root interval, not a proof of absence in arbitrary Windows
logs. Pinned root-interval and exact physical fragment coverage is
independent from raw-history visibility; the previous known raw
parser truncated a multipage dirty-table payload addressed by the
tail, and the bounded lookup and #78 replica evidence resolve it.

### Reachability is more than raw presence or valid record header

| Static observation | Latest RSTR 0 | Previous RSTR 1 |
|---|---:|---:|
| Oldest LSN / current LSN | 1072982 / 1073073 | 1069905 / 1072982 |
| Checkpoint analysis-start LSN | 1072982 | 1072494 |
| Complete retained records / physical fragment incidences | 4 / 4 | 80 / 84 |
| Retained SI+Forget pairs | 0 | 4 |
| Retained Forget operations | 0 | 26 |
| After-checkpoint action operations | 29,30 | 29,30,31 |
| Checkpoint dirty-page entries | 0 | 4 |
| SI updates satisfying previous checkpoint DPT target/range, LSN floor and exact LCN mapping | 0 | 4 |
| SI updates or terminal pairs observed after checkpoint start | 0 | 0 |

For previous RSTR the qualifying SI LSNs 1071315, 1071678, 1072052,
1072423 each predate checkpoint start 1072494. Their actual MFT
VCNs are within validated dirty page spans of slot 24, their LSNs at
or above the corresponding oldest LSN, and both target LCNs match
the resolved MFT run and DPT LCN subrange. The FILE header LSN and
full SI suffix currently match the **update**, not terminal LSN,
for all four. This is potential redo *coverage* (in the actual
snapshot they already meet the home-LSN skip condition), not
execution of redo on an old home or observation of a durable terminal
before any home update. The latest root has empty dirty and
transaction tables: no SI pair to analyze. Both tails contain the old
checkpoint; latest tail alone covers the three newer root fragments,
logical target47 circular page is all FF. The later tail has a
higher complete LSN than the previous RSTR, but these newer records
are checkpoint/table data, not a demonstrated new SI/Forget pair
after a still-durable old restart root. Neither root observes an
in-flight SI transaction, committed-but-not-homed SI nor a native
decision-only failure/cut state.

## Exact minimal reader-side obligations (not a producer protocol)

Source references use the exact digest-pinned
[Linux ntfs3 v7.3.8 fslog.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c)
and [NTFS-3G recover at 02314e9](https://github.com/tuxera/ntfs-3g/blob/02314e9497e4144da4b6625046f04d37e8f9f8ee/ntfsprogs/ntfsrecover.c).
Only inspected code; not executed. The source reads/logically
recovers a log and has reset/clean behavior, not a verified native
append producer. Keep reader behavior and normative producer
durability carefully distinct.

* [Linux record validation L694–734](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L694-L734)
  expects nonzero transaction byte offsets aligned to the native
  restart table layout (24-byte table header + 40-byte transaction
  slots), aligned redo/undo offsets, target attributes/LCN extent
  when required and sufficient record length. Shape validation is
  not transaction authority or safe publication.
* [Analysis L4559–4630](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L4559-L4630)
  first resolves the checkpoint/start, begins processing after it;
  makes missing slots active, maintains previous/undo-next state,
  and uses a compensation record's undo-next link where indicated.
  [Terminals L4832–4848](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L4832-L4848)
  distinguish Prepare -> prepared state, Commit -> committed state,
  Forget -> free transaction slot. It does not impose a preceding
  explicit Commit in the Forget case. The qualified native sample
  shows that a direct linked Forget can exist; neither is evidence
  of when the producer may durably publish Forget.
* [Redo floor / needs-replay L4873–4893](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L4873-L4893):
  considers dirty-page oldest LSN and transaction first LSN.
  [Redo L5052–5197](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L5052-L5197):
  forward redo of dirty page records (matching target/open slot,
  LSN floor, allocated mapping), not merely records with a Commit
  flag. Non-home terminal actions skipped. [Home LSN gate](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L2882-L2898)
  plus [resident update](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L3380-L3433)
  and [LSN publication](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L3820-L3833)
  use action LSN on an applicable valid FILE, not terminal LSN.
* [Undo L5209–5315](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L5209-L5315):
  active slots with nonzero undo-next chain only; others freed.
  The Linux reader's prepared-state exclusion is not a universal
  producer commit rule. For an SI seen in analysis, no terminal
  leaves an active undo obligation; a reachable Commit marks
  committed, direct Forget removes slot; redo eligibility remains
  an independent dirty page/LSN/open attribute obligation. The
  code does not generate native durable Commit/Forget/CLR producer
  records as evidence of repeated interrupted recovery.
* [Client LSN range L1174–1179](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L1174-L1179),
  [actual record walk L2440–2639](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L2440-L2639)
  require actual readable embedded LSN, client identity and complete
  payload/continuation. [Root choice and tail scan](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L3968-L3998)
  and [tail sequence/end handling](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L1947-L2098)
  can advance current LSN beyond a restart header; valid tail
  promotion in [reader L2215–2253](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L2215-L2253)
  actually writes a recovered page. None is a producer flush ordering.
* The separate [NTFS-3G mark_transactions](https://github.com/tuxera/ntfs-3g/blob/02314e9497e4144da4b6625046f04d37e8f9f8ee/ntfsprogs/ntfsrecover.c#L2314-L2355)
  marks a selected Forget and matching earlier same-ID actions
  subject to its committed-LSN cutoff. [Initial cutoff](https://github.com/tuxera/ntfs-3g/blob/02314e9497e4144da4b6625046f04d37e8f9f8ee/ntfsprogs/ntfsrecover.c#L2933-L2950)
  uses client restart LSN and [later tail](https://github.com/tuxera/ntfs-3g/blob/02314e9497e4144da4b6625046f04d37e8f9f8ee/ntfsprogs/ntfsrecover.c#L4208-L4219)
  may advance it. This independent recovery utility is not the
  same analysis/undo state machine, and neither heuristic establishes
  a normative producer terminal protocol.

## Exact absent evidence and stop condition

See [MINIMUM-REFERENCE.md](MINIMUM-REFERENCE.md). Native evidence still
cannot bind #95's abstract decision to a real Commit/Forget: no target
geometry, no native SI linked action after analysis start, no actual
committed-but-unhomed SI, no ordered publication/ack observation. A
static final image where SI+Forget exist (and home already new) permits
many orderings, including terminal published *after* home. Cannot decide
from it whether one log fence containing both action and Forget before
home is lawful. No new native decision records, cutpoints or actual
restart simulator are justified. A producer/reference yielding
verified durable complete action+terminal reachable via retained root/tail
**could** allow fewer log publication fences and less RSTR churn; this
is a conditional architecture hypothesis, not a measured improvement.
Existing checked home and DATA durability, errseq, full physical
before/after and bystanders remain obligatory. No default, I/O or source
driver changed.

## Reproduce

From repository root, exact four pinned public inputs (numeric SHA256
in results.json), Python 3 and host rustc 1.85.1 tested -D warnings:

    sh research/native-terminal-reachability/run.sh /path/sample.zip /path/LogFile.py /path/linux-fslog.c /path/3g-ntfsrecover.c

The URLs are the exact prior pins:
[archive](https://github.com/jschicht/LogFileParser/blob/30827368f305b3b7f98417ad06fb1e299e6aef7e/SampleTinyNtfsVolume.zip),
[parser](https://github.com/msuhanov/dfir_ntfs/blob/ec3ae0884048ade106c91a68dab7c9fb3af393bf/dfir_ntfs/LogFile.py)
and both source revisions above. The script makes no network/device call;
verify digests, build isolated codec and roundtrip, exact JSON comparison.
Only numerical audit output persisted, all source/sample bytes unchanged.
