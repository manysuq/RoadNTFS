# Native SI transaction: bounded codec + conditional restart model

Follows #73–#79 native LFS prerequisite research and the #94 feasibility
audit. See [DESIGN.md](DESIGN.md) for precise semantic boundaries,
persistence assumptions and gated C/Rust integration plan.

**No RoadNTFS runtime or default changes.** This is a standalone
dependency-free (apart from the existing isolated #76/#77 codecs)
Rust / Python **in-memory** model, not an actual native $LogFile producer,
Windows-compatible transaction, journal bootstrap, native restart
walk/replay, general writable driver, or qualified native recovery.
There is no disk image/VM, mount, raw storage access, actual flush or
power-cut experiment. It does NOT turn ordinary dirty-mount refusal
into real recovery.

## Wire slice

Fixed synthetic 4 KiB MFT group, 1 KiB FILE 64 sequence 1 in the first
slot, 512-byte fixup stride, SI 48-byte resident value, 40-byte
equal-length redo and undo suffix at byte 88. Only mtime/ctime differ
within the suffix, with ancillary native FILE header LSN and fresh
USA tag. MFT DATA slot 24, VCN 16, LCN 20, target_blocks=2 as previously
tested native shape; LSN 1,073,160, predecessor 1,072,648, sequence
width 45 for 2 MiB log geometry. These geometry and identity values
are predetermined synthetic operands, not general volume authority.
Other three groups slots are exact opaque bystanders, not a mountable
synthetic NTFS volume. Current Standard changes SI/FN/INDX together;
this SI-only model does not replace that contract.

The Rust candidate uses native LFS 1.1 wire and placement codec to
produce a single independently decodable proposed RCRD with an
UpdateResidentValue 7/7 action. No generator/encoder for commit,
Forget, CLR, tail, RSTR, client bootstrap, checkpoint or publication.
It validates exact page bytes, header/LSN/link/location, target MFT slot,
record/value/VCN/LCN coordinates, complete exact undo/redo suffix
and expected constructed postimage. Structurally valid but differently
re-protected native actions are rejected. No action targets anything
other than explicitly admitted fixed synthetic fixture.

## Semantic slice and fault model

An **abstract model-only reachable decision token** must match the
complete valid intent. It is not a native log record or an assertion
that native producer/restart ordering has been solved. Complete
trusted old group from fixture is required through every simulated
restart; how to obtain this securely on actual dirty mount remains
unproved. Untouched bytes are checked exactly against that trusted
old/derived new pair. Ordinary DATA durability is an abstract
precondition; this model neither reads nor writes DATA.

Runtime requires checked intent then decision/reachability, then home
completion/fence/errseq plus actual exact postimage, before ACK.
Terminal failure poisons the runtime; no observed bytes synthesize a
success. No-steal: undecided state permits only exact old home.
With durable decision and exact intent, each actual home sector must
equal its old or new alternative: redo exact complete new outcome,
or recognize already-new without repair. Repeated recovery interruption
is another subset of sectors of this very same exact target. No
log clearing, root retirement, clean flag or actual mount. No undo of
a partially written undecided home: such state violates no-steal and
is refused; the equal-length undo wire payload is validated, not run.

Synthetic cut enumerations assume all-or-nothing 512 B sectors and
arbitrary subsets stable at cut, successful flush completing earlier
writes, no later loss of an established durable record, no foreign
writers, and trusted full old group. These are assumptions, not a
claim of device atomicity, full store integrity or general NTFS safety.

## Verified cloud results

Built and run with Debian rustc 1.85.1, edition 2021, -D warnings, -O.
Independent Python constructs all old/new/intent byte arrays with
separate struct packing, LSN arithmetic and fixup code, compares every
byte with actual Rust output, then checks every emitted outcome with an
independent sector-subset oracle. Rust compares actual recovery
returned image exactly against the expected complete group before
emitting a classification. The Python oracle checks completeness and
uniqueness of all rows; no hidden skipped arm. [results.json](results.json)
contains exact SHA-256 and counts, not a performance result.

| Proof | Result |
|---|---:|
| Rust deterministic units | 8/8 |
| Independent exact old + new + RCRD native wire bytes | 12,288/12,288 |
| Changed raw home bytes | 12 (all within permitted LSN/USA/timestamp regions) |
| Exact bystander bytes | 3,072/3,072 |
| Intent sector subset cuts, no decision | 256/256 OLD |
| Premature abstract decision with incomplete intent | 255 refused; 1 complete redeems NEW |
| Home sector subset cuts, complete intent + decision | 192 exact NEW redo; 64 already NEW |
| Home sector subset cuts, absent decision | 64 exactly OLD; 192 changed states refused |
| Interrupted recovery pairs (256 x 256) | 28,672 exact NEW redo; 36,864 already NEW |
| Injected one-bit mutations at every byte of intent, old and new home | 12,286 refused; 2 allowed exact alternate-sector states |
| Completion/fence/errseq combinations at each of three stages | 21 failures no ACK, 3 successful steps (only final home permits ACK) |
| **Total independent cut/corruption/status rows** | **78,872/78,872** |

The two bit mutation observations are important: XOR(1) of lower
second-sector USA trailer byte at raw FILE offset 1022 converts that
*entire* sector to its exact old/new counterpart, with the other sector
unchanged. The oracle initially assumed all flips were corruption to
refuse, then independently compared the whole exact alternatives;
these two states are allowed modeled tears, and with an established
decision replay returns exact NEW. This does not claim arbitrary
corruption detection (an indistinguishable allowed state cannot reveal
why it occurred). Every other one-bit mutation of the given originals
and intent was rejected. Unknown bytes or unqualified decision remain
refusal, never accepted as success.

## Reproduce

From repository root, an ordinary host rustc and Python 3; no
network needed. Build/test only pure host libraries, temporary binaries
and in-memory simulation:

    sh research/native-si-restart-model/run.sh

The command independently rebuilds all three Rust libraries and the
test/trace programs, runs each unit, reruns the oracle, requires exact
saved JSON equality. The non-default local compiler location can be
specified through RUSTC/RUST_SYSROOT if needed.

## Architectural implication

Combining record and decision publication in a single persistence phase
cannot be justified merely by log/USA layout. The 255 deliberately
inconsistent early-decision cuts are **outside** the valid dependency
protocol; fail-closed is safer, not proof native recoverability.
Real native producer evidence must show that whenever a reachable
decision survives, its complete redo/undo and dependencies survive.
Only under that prerequisite can a single checked intent+decision
persistence epoch be considered, then home and DATA durability before
ACK. This is a future opportunity relative to a naive multi-phase WAL,
not a new measured speedup or a claim that the currently faster
ordinary compiled wave can be accelerated by semantic shortcuts.
Both older native roots retained, no reuse/retirement/close authority.
The #75 512 B cluster snapshot and #79 producer evidence are not
the missing normative target-profile producer and native restart proof.
