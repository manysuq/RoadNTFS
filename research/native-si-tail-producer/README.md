# Standalone SI tail producer with both retained restart roots

**Research-only conditional proof.** Builds on the exact live synthetic #97
reference in `../native-live-si-reference`. No driver, mount/write path, real
volume, private trace, Windows image, or actual native recovery is involved.
This is not a generic NTFS producer or a Windows compatibility claim.

## Why this architecture

The actual #97 durable boundary already contains native SI UpdateResidentValue
and its directly linked ForgetTransaction in a single completed tail write,
with OLD home and two independently reachable restart intervals. This suggests
a bounded **two checked persistence phase** transaction candidate: publish the
qualified tail containing both records as one persistence phase; only after
verified completion may write the exact home cohort as another persistence
phase. Existing reachable restart roots and predecessor tail must remain intact.
No acknowledgement before the home completion (and any separate application
DATA obligations). No checkpoint retirement or clean-mount permission follows
from these two phases. This is a count of the proposed phases, not a measured
speed or a claim that two physical flushes suffice for general NTFS operations.

The Rust generator starts from the actual seq794 baseline, without copying
future transaction records. It appends exactly two new records to logical
page 26 at the recorded free offset, computes new LSNs from the actual
44-bit sequence width, retains all prior rooted records, and replaces only
inactive tail copy 3. The checkpoint root bytes, ring and active tail 2 are
untouched. It is intentionally limited to the exact known 4 KiB/1 KiB active
NTFS LFS 1.1 fixture, FILE38 and this specific equal-length SI resident byte
range. It never writes a FILE, log, or disk outside its generated temporary
regular-file arrays.

The 120-second mutation's action body is independently byte-equal to the
observed native UpdateResidentValue body; its Forget body is also exact. The
new generated LSNs are `0x203541` and `0x20355c`. Two other synthetic timestamp
increments exercise independently decoded wire generation and exact protected
home bytes. No other resident attribute, FILE_NAME, user data or extents are
changed. The 4 KiB home candidate includes FILE36/37 re-protected with their
next USA sequences (no logical changes), target FILE38 with independently
reconstructed redo, LSN and USA, and the unallocated zero FILE39 slot unchanged.
The normalized inverse applies the decoded undo and restores old LSN/USA;
this is an exact byte equality, not execution of native undo.

## Important new result: do not infer atomicity from USA

The actual observed native inactive tail and its overwrite had the **same**
USA tag `0x6bf7`. Under hypothetical independent atomic-512-byte sector cuts
between those two actual byte arrays, all 126 distinct nontrivial mixed pages
passed the independent DFIR USA/page parser. This does **not** show that any
such cut occurred, passed further rooted record validation, or was accepted by
Windows. It is a counterexample to using USA success alone as proof that the
physical overwrite is whole.

The generated bounded candidate instead uses fresh distinct tag `0x6bf8`
(proposed policy, **not** Windows's observed tag schedule). The independent
reader accepts the complete page; all 254 mixed masks fail USA/page validation,
and every one of them independently falls back to the exact prior active tail.
The two retained roots independently reach the new complete update/terminal:
4→6 and 35→37 rooted records including the original checkpoint and dependencies.
The former root lacks initial target DPT and analysis adds it; the latter's
existing target DPT maps slot 24, VCN9, LCN85854 with its original earlier floor.
The source-level ntfs3 and independent DFIR qualification are inherited from
#97; neither is native runtime recovery execution.

## Dependency and fault proof

Python independently implements packing, LSN computation, USA, action-derived
exact FILE reconstruction and normalized inverse. It compares all generated
bytes with Rust; the independent DFIR parser verifies actual native record and
checkpoint reachability. Corrupting the USA trailer of either retained root or
the prior active tail causes conservative rejection. Both copies and every
referenced checkpoint dependency are verified against the trusted fixture.

The Rust and separate Python classifiers enumerate 65,536 tail/home pairs per
variant, under **whole 512-byte old-or-new sector** assumptions. Results per
variant (numbers are masks, not unique raw images):

| State | Pairs |
|---|---:|
| OLD (no new decision, exact old home) | 1,020 |
| REDO (new qualified decision, home old/mixed) | 252 |
| ALREADY_NEW | 4 |
| REFUSE (home changed without a whole decision) | 64,260 |

An ordered producer cannot reach the last rows' dependency violations: while
phase 1 is incomplete, the home must be OLD; after phase 1 is verified, phase 2
may be partial. Every permitted ordered cut returns an exact OLD or NEW cohort.
Recovery retries enumerate another 65,536 pair masks per variant with the
complete new decision retained; 53,872 redo, 11,664 already-new, zero refusal.
All 4,096 tested one-bit mutations of the exact NEW home are outside the allowed
whole-sector family and refused per variant. Detailed deterministic output is
`results.json`. None of these counts is a measured failure probability.

## Stop conditions before kernel integration

- The model receives a **trusted full OLD 4 KiB cohort** and the exact generated
  NEW cohort. A native SI record alone carries only a 63-byte undo/redo suffix;
  it cannot certify every untouched byte of a torn FILE or unrelated neighbors.
  A runtime needs a durable, independently validated source of complete cohort
  authority, or proof that every required byte can be recovered unambiguously.
  This is the next major architecture blocker. Do not recover from arbitrary
  corrupt home based solely on a successful USA or matching target LSN.
- This model requires an already established particular active LFS topology:
  both retained roots, prior tail and exact mapping. It does not bootstrap an
  empty/all-FF log, generalize checkpoint generation, transaction IDs or log
  wrapping/retirement, or repair missing dependencies. No general clean-close,
  native reboot replay or actual Windows interoperability test was performed.
- The observed underlying guest uses **fixed USB, actual 512/512, Quick removal
  (guest write caching disabled)** on QEMU/NBD with durable backend FUA/FLUSH.
  Other storage protocols/sector atomicity/cache behavior need their own
  evidence. The atomic-sector assumption is a mathematical model and not a
  guarantee from either the captured guest or its host SSD.
- Ordinary checked durability/dirty-refusal and future native recovery must
  remain separate. Do not enable this path in the driver, release dirty mount
  refusal, or advertise performance until the missing independent authority,
  restart lifecycle, and actual crash/replay tests have been addressed.

## Reproduction

Needs Rust >=1.85 and Python 3; no dependencies beyond standard libraries and
the two pinned source files required by #97. Use the same exact DFIR LogFile.py
(SHA-256 `e3bb9d488c5fed46c28fc44c486a45df100808b0d09cce9d3ab78b9bdf347b5e`)
and Linux `fs/ntfs3/fslog.c` (SHA-256
`45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b`) documented
in `../native-live-si-reference/README.md`. The public fixture is the only
source of on-disk input. From the repository root:

```sh
sh research/native-si-tail-producer/run.sh /path/LogFile.py /path/fslog.c
```

Optional `RUSTC` and `RUST_SYSROOT` allow a standalone compiler. The runner
compiles into its private temporary directory and compares deterministic JSON
byte-for-byte with this commit's expected output. It does not run QEMU, access
block devices, alter a filesystem, download software, or use a guest image.
