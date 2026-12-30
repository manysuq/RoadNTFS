# Standard two-target expected ownership: first executable source slice

## What is actually proved

This builds on the actual source/admission and synthetic geometry audit
in [#103](../standard-concurrency-audit/README.md). Nothing in the working
Standard driver, its default, the existing DATA sink, native journal, or
kernel ABI is changed. The current checked Standard path is still
single-target and mount-serialized. It refuses dirty mounts.

The new C source is a deliberately bounded **standalone, memory-only**
versioned registration and one expected-union owner, with independent
per-target pin/map/rank/stamp state and one global pending lease. It
provides a concrete implementation seam for the next kernel integration,
not a replacement for the existing Rust native metadata producer.

The harness generated both actual native 128 MiB NTFS fixtures again
using the #103 tools, complete independent raw ownership census and
native tool checks. It compared each reproduced #103 result exactly.
The resulting facts were supplied separately from the registration
claim. The C owner admitted the parents-first actual layout, capturing
45 different physical 4 KiB groups once (184,320 bytes). It rejected
the interleaved layout because one target's writable FILE cohort is the
other target's required parent-read cohort. The duplicate inode and
allocation/change counterexamples were independently exercised too.

The test-only observer opens the generated image read-only, checks exact
regular-file identity and size, reads the physical group bytes, and
compares them to an independently extracted raw snapshot. After that
all simulated changes are made to memory caches only. The runner
checks the entire synthetic image SHA-256 before/after the C program;
it is unchanged. No native timestamps or dirty flags are written by this
prototype.

## Reproduce

On the Pi, GCC 16.1.1 and Python 3, with the matching previously inspected
ntfsprogs/libntfs-3g 2026.11.30 packages from #100/#103:

```sh
D=research/standard-two-target-owner
python3 -B "$D/run.py" --tools /path/to/usr/bin --lib /path/to/usr/lib --include /path/to/usr/include
python3 -B "$D/run.py" --sanitize --tools /path/to/usr/bin --lib /path/to/usr/lib --include /path/to/usr/include
```

Both outputs were byte-identical to [results.json](results.json), including
AddressSanitizer and UndefinedBehaviorSanitizer. The runner builds only
two unprivileged user-space executables in a temporary directory, creates
new temporary regular image files, and deletes those temporary files.
The generated manifest, snapshot and image are not published or retained.
The existing #103 package/source provenance and geometry checks remain
requirements rather than substituting a made-up layout.

## Registration contract and authority boundary

`owner.h` defines a bounded in-memory version 1 research registration
with distinct magic ST2R. It is not a serialized disk format, RTL5
extension or production capability. The separate `facts` input is
produced by the #103 raw parser and independent native tools, not by the
claimant. There is still no new qualified private control/reserve grant.
A trustworthy production caller must derive its corresponding facts
from the actual full validated native census, check the exact new
control/reserve/origin identity, and exclude other writers using the old
mount's admission rules. The prototype cannot establish those facts from
an arbitrary user-supplied claim.

`admit` requires exactly this bounded 4K cluster / 1K FILE profile,
two targets, a matching volume identity, complete exact initialized
16 MiB DATA maps, FILE and parent identities/sequence, root/external
index roles and attribute IDs. It checks claim versus facts fieldwise,
not a pointer assertion or padded-struct equality. It requires the
canonical per-target read scope (common plus its parent, FILE and
external index); each output/parent belongs to the correct kind of
allocated native stream. It validates every DATA LCN against the
authoritative allocation table (inode, attribute type, ID and name),
bounded contiguous VCN coverage, no hole or overlapping physical run.
It rejects target/parent alias, any cross W/W or either W/R at physical
4K granularity, including the actual interleaved parent-read collision
from #103, DATA overlaps, unknown roles and guard conflicts.

The single expected owner then deduplicates all exact read and writable
groups by physical coordinate, assigns per-target writable roles and
one distinct mount-global guard role, verifies exact source and
independent reference bytes, and requires the complete primary and
mirror predecessor images to match. A partially read or conflicting
registration does not expose a usable owner. Sharing a read-only parent
and root is allowed only for this restricted no-namespace-change
profile; guards are global, never available as per-target output.
`admit` initializes a fresh zeroed object only; it refuses reinitializing
an accepted/failed owner.

The object currently has statically bounded arrays (including capacity
for 194 full 4 KiB expected groups); 184,320 is the actual captured byte
count, **not** the complete prototype's allocated RAM. The two
per-target 4,096 × 16-byte stamp arrays occupy 65,536 bytes each. A future
kernel owner should allocate the exact validated union once, not use
this oversized test object or duplicate the original ~2.48/~3.73 MB
full expected buffer.

## Per-target state, serialized lease and publication seam

- Each independently verified target is pinned by identity, sequence,
  fixed size and opaque pin cookie. It gets an explicit slot and map
  lookup. The other file's cookie, sequence or physical page does not
  grant access to this file.
- Per-target dirty stamps use independent monotonically increasing ranks
  and ticks. The selected batch derives its timestamp from its own
  highest admitted mark, not the other file's rank. The old monotonic
  published-rank rule is preserved if an older page is subsequently
  drained. An unknown target cannot acquire a pin; a stale known pin
  or changed mapping poisons the owner.
- All operations run under the caller's single lock. Tests use two
  pthread workers with 8 epochs per worker, each performing the complete
  model operation under one mutex. The global lease token additionally
  forbids another preparation or new dirty marking while a transaction
  is pending. This tests single ownership, not concurrent disk execution.
- One active lease covers the exact two native metadata groups for one
  target, or the mount-global guard pair. The candidate and separately
  constructed shadow must bind phase, target, chosen rank/ticks and
  both exact output coordinates. It checks the full expected union
  predecessor, both proposed full afterimages and role restrictions
  before issuing the token. No target can publish the other target's
  FILE/INDX or global guard.
- Publication validates token, phase, target, pin, exact pair and the
  full union successor (including untouched shared groups), and the
  mock checked completion/fence/predecessor/readback/errseq fields before
  changing either private expected page. It clears only the selected
  target's admitted marks and advances only its published rank/ticks.
  The independent reference state checks every mark of both targets and
  every exact captured page after each successful epoch. A replay,
  uncertain or partial completion, cross-target mismatch, or exact
  verification failure poisons the entire owner without publishing
  either expected successor. Attempting clean publication before both
  targets drain fails.
- The guard lifecycle is exercised as an independent global pair, with
  dirty-before-times, both mappings drained before clean, release of both
  pins, and conservative poison on failed DIRTY or CLEAN. No private
  journal or native recovery semantics are introduced.

**Important boundary:** the host completion flags are deliberately a
test seam, not trusted evidence or a device receipt. The opaque marker
pages test full-page ownership and atomic private publication; they are
not valid native SI/FN/INDX or $Volume flag updates. Independent shadow
is a byte-level owner/model check, not a second actual native stamp
producer. Neither API can ACK user I/O or prove physical atomicity or
persistence. Full-union post comparison is a conservative host-test
check, not a proposed extra device read loop or a claim that the current
fast path would retain its timing. In a kernel integration the existing
actual producer and independent native shadow must supply the pair,
the existing actual checked sink must report completion, real checked
fence and exact postimage, and mount-wide errseq/error latch must still
propagate as in #93. Private publication does not prove a disk write.

## Tests and result

The accepted actual layout passed 87 counted host checks/epochs. The
negative actual layout was refused separately. Cases include malformed
version/target count/flags/size/volume, mismatched sequence/parent,
data attribute/extent/read scope, contradictory census or ownership,
duplicate target, actual cross W/R, guard alias, source-read failure
and independent raw-byte mismatch; stale/cross target pin and map;
dirty-before-times; rank/ticks independent across targets and monotonic
within one owner; candidate binding/shadow/role mismatch; token replay
and exhaustion; actual partial model pair, missing completion or fence,
predecessor/readback/errseq error, second-page and unrelated-page
corruption, failed reads; both guard phase failures; clean refusal with
pending marks; two serialized host workers. Failures are checked against
unchanged private expected bytes, retained target marks and poison.
All tests and sanitizer runs are on Pi5, with no kernel module or device
writes. The C test mutates its own heap only.

## Exact next kernel gate

The remaining work is not removing locks or inventing a cache hit: the
existing staged #93 `OwnedMetaTxn` binds a singular MetaProof, one
stable expected-wire allocation and one lease. Use the registration
logic here as a design/test seam, not a direct C replacement of that
Rust owner.

1. Add a separate, fixed-count versioned two-target grant alongside old
   RTL5 (do not reinterpret the old grant). Build a real synthetic
   two-target QEMU image with full old-equivalent private control/reserve,
   origin, guard and map qualification. Derive and independently
   compare all canonical scopes, map, allocation census and complete
   native FILE and index geometry. Refuse the negative layout and every
   stale/overlap/unsupported mapping before enabling either pin.
2. Refactor Rust binding to a single owner of the actual expected wire
   union, two distinct TargetProofs (selected locator / FILE proof /
   compiled stamp), one GuardProof, and a single LeaseBook with an
   explicitly bound target and token. Resolve both proof regions to
   the same canonical physical-coordinate union, have the independent
   older exact native producer compare the real pair, keep C const
   borrows only during the existing serializer and preserve the original
   ownership-transfer/release checks. No independent mutable clones.
3. Distinct per-target descriptor, inode pin, parser+range-map identity
   and dirtystamp/rank; select the target at typed admission, compare
   its map against the parser at each actual writeback selection, retain
   old inode lock and both mount locks and the one borrowed WB/extent
   workspace. Do not acquire or wait for folios while holding write_lock
   outside the existing contract. Keep existing checked DATA sink and
   FILE/INDX wave, exact checked completion/fence/postimage/errseq and
   error shutdown rules. This work does not change the DATA writer.
   Shutdown drains both actual mappings and only then allows checked
   clean guard, releases both pins and the unique owner.
4. Only after a compiled kernel/guest is available and the actual new
   grant is validated, exercise the full QEMU gates in #103, with
   independent exact full NTFS postimage, stock/native readonly reopening
   and clean reopen, old single-target control, all faults and dirty
   refusal, then matched one-versus-two active file producers and real
   per-member timings/lock hold/wait. This stage provides no such QEMU
   throughput, latency, or recovery claim. The Pi had GCC, but not a
   prepared Rust/kernel/QEMU toolchain, and the cloud executor was
   repeatedly unstable.

The new source slice establishes a concrete checked owner/target API
and its first tests on actual native placement facts, without weakening
the live driver. No main/default/runtime changes.
