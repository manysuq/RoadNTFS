# Initially fragmented native files: the original map is a basis, not an address

**Scope:** an ordinary private compact S-write profile for a preallocated 16 MiB target and 256 KiB alternate native file. Their initial physical layout is no longer required to have one run each. Only plain, fully initialized, singly linked, nonresident files on the qualified NTFS geometry are admitted. The test module is bound to the fixture at build time; a universal enrollment, common F protocol, arbitrary sparse files, crash results and speed claims are outside this result.

An ownership bit/table chooses a logical `(initial owner, initial VCN)`, never a physical block number. `native_origins.rs::Basis` validates the complete two source runlists (logical extent, volume bounds and pairwise disjointness) and composes **both** the exchange boundaries and original native fragmentation. Adjacent spans are coalesced only when their physical sequences really meet. The common `PairEncoder` writes signed NTFS mapping-pair deltas; the existing native parser checks every reconstructed span through EOF. Limits: at most 32 source runs per file, and the actual writable native FILE must fit independently in its own record. Neither bound is a general NTFS format limit.

The kernel additionally re-parses the trusted native seed FILEs, checks owner/file number, sequence, flags, link count, no alternate/named data, sizes, initial VCN/LCN/count of **every** run, and the whole candidate and checkpoint pair. The existing volume census still reads the actual allocation bitmaps and allocated MFT entries: it protects each enrolled extent individually with its true native owner, plus both bitmaps, volume guard/mirror, control and MFT homes. It checks full physical coverage, overlap and unique claim. Merely seeing an allocated bit, a first extent or an address within a min/max envelope is insufficient. The writer projects a changed page to its previously selected scratch origin; `fg` does not relax the existing DATA and D fences, native HOME or final close. The bounded, immutable C/Rust enrollment view is generated only for these disposable test modules.

## Positive results

- The stock allocator itself created three target and two scratch extents by interleaving ordinary ntfscp growth with unrelated files. These inputs are genuinely fragmented, not a fabricated split of a contiguous range.
- Independent read-only experiment: six ordinary relative exchanges included both **original target** discontinuities and crossed the **scratch** run boundary. The last native pair used 13+8 runs. Two kernel mounts (unmodified writable-disabled RoadNTFS and stock ntfs3), ntfscat, the bitmap, four interleaved bystanders and the rest of the 128 MiB regular image matched the model. This first proof alone does not count as a writable kernel result.
- **Actual writable RoadNTFS, split target/reserve native MFT home groups:** six real buffered fsyncs over 24 logical page writes in two sessions; two cold no-edit remounts; six DATA decisions, checkpoints at 3 and 6. The native run counts were (4,4), (5,6), (8,6), (8,6), (9,7), (13,8). Independent byte equality of the *entire* 128 MiB closed volume covered both FILE postimages, every selected and previously held payload, duplicate H/D/C controls, bitmap and unrelated files. A separate stock ntfs3 kernel then read both logical files exactly without modifying the image. [Machine observations](positive.json).
- Six targeted Rust tests include complete pagewise equivalence across seven alternate native cut locations and canonical physical coalescing across an original boundary. For live proof the untouched data scan is **not removed**.

Run under the pinned research environment with only temporary regular images:
```sh
rustc --edition=2021 -O --test research/ownership-origins/origin_readout.rs -o /tmp/origin-tests
/tmp/origin-tests
rustc --edition=2021 -O research/ownership-origins/origin_readout.rs -o /tmp/origin-readout
ORIGIN_BIN=/tmp/origin-readout python3 research/ownership-origins/origin_fixture.py
python3 research/ownership-origins/fragment_normal.py split
python3 research/ownership-origins/fragment_normal.py shared
```
The pinned toolchain may require its own loader (set `ORIGIN_LOADER`); ordinary VM runs use the same common `POOL_TIMING_LOCK`. No external volume path is accepted.

The same six ordinary kernel/fsync decisions and independent raw/stock verification also passed on shared MFT groups (as well as the separate split-group run). See `kernel_shared` in the observations.
