# Native LFS v1.1 wire prerequisite (host-only research)

Bounded Rust codec for separate in-memory NTFS journal structures, following draft #75's pinned public sample. This is not a kernel writer, journal initializer, publication state machine, replay, or proof of recovery. No driver/default changes. Native routing/ordering remain separate engineering gates.


## Scope and interface

The library is dependency-free, allocation-free and `no_std`. It is not
linked into RoadNTFS. All encoders operate on caller-provided slices or
separate 4 KiB in-memory arrays. No part issues disk I/O, chooses a durable
generation, initializes an empty log, publishes a tail, reclaims log space,
or declares an acknowledged filesystem transaction.

- `Geometry` encodes/decodes native LSNs with spare-offset-bit rejection,
  bounded logical pages, aligned record offsets and checked sequence width.
  At 2 MiB the native width is 45, as seen independently in #75.
- `unprotect/protect` require the fixed v1.1 RSTR/RCRD USA layouts and
  validate all tags before returning decoded bytes. Protection requires an
  explicit caller-supplied sequence; it cannot establish an ordering
  policy. Encoders preserve unmodeled bytes in a decoded backing page.
  Exact byte roundtrip against all initialized reference pages verifies
  that distinction.
- `Restart`, `RecordPage`, `RecordHeader` distinguish physical tail
  positions and logical circular destinations, client identity, lengths
  and earlier record links. Their validators are intentionally restricted
  to the observed 4 KiB-page / 512-byte-USA / one-client v1.1 wire profile.
  A field-valid closed RSTR is **not** evidence of clean shutdown.
- `ActionHeader` checks the LCN extent, checked redo/undo ranges and overlap,
  and serializes explicit payloads. The timestamp example represents the
  planned 40-byte equal-length suffix in a 48-byte SI, not a filesystem
  write or a transaction producer.
- `Checkpoint` encodes a complete 112-byte NTFS client restart payload;
  table references pair nonzero LSNs and lengths in the bounded checkpoint
  interval. `TableHeader` validates exact capacity, allocated count,
  bounded free-chain coverage and typed indices. Open attribute, dirty
  page, transaction and attribute-name entries have independent field
  encoders. Opaque native fields are preserved but have no runtime
  semantics here.

This codec is **bounded**, not a generic LFS version 2.x/3.x reader,
arbitrary historical-record walker or writer. It rejects unsupported
geometry and record forms; the accepted 4 KiB cluster field is a wire
shape, not native evidence for that profile. It is intentionally not an
on-disk bootstrap API. Future runtime integration needs an explicit proof
of supported geometry, current ownership, safe operation and publication
invariants, not merely a successful decode.

## Reproduce

From repository root, with a matching Rust host compiler (tested with
Debian rustc 1.85.1), Python 3 and the two exact licensed public fixture
inputs linked in [#75](../standard-native-reference/README.md):

    R=research/native-lfs-wire
    O="$(mktemp -d)"
    rustc --edition=2021 -D warnings --crate-name native_lfs_wire --crate-type rlib "$R/lib.rs" -o "$O/libnative_lfs_wire.rlib"
    rustc --edition=2021 -D warnings --test "$R/tests.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" -o "$O/wire-tests"
    "$O/wire-tests"
    rustc --edition=2021 -D warnings "$R/audit.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" -o "$O/wire-audit"
    python3 "$R/verify.py" --archive /path/to/SampleTinyNtfsVolume.zip --dfir /path/to/dfir_ntfs/LogFile.py --audit-bin "$O/wire-audit"

The only sample input is the fixed SHA-256 public archive. The verifier
uses the #75 independent Python / separately pinned DFIR parser with
recovery disabled; no sample bytes are extracted to disk. Rust receives
only the exact log member bytes on stdin. The static audit resolves the
known logical page 47 from its observed physical tail 2, checks the
previous checkpoint bytes identical in both tails, and resolves both
checkpoints and the previous dirty-table continuation across page46/tail2.
This deliberately does **not** implement generic tail recovery. The input
partition and log are never mounted, replayed, or modified.

## Measured result

Final tested code commit `75855b6`, rustc 1.85.1, warnings denied. Tests
completed successfully after restoring the disposable cloud from a saved
Pi/GitHub checkpoint. See [results.json](results.json).

| Independent check | Result |
|---|---:|
| Deterministic in-memory unit tests | 8/8 |
| Exact raw native RSTR/RCRD page decode/encode/USA roundtrips | 47/47 |
| All-FF pages (not treated as initialized) | 465 |
| Complete client checkpoint payload roundtrips | 2/2 |
| Typed native restart table roundtrips | 3/3 |
| Attribute name entries, exact dump encoding and independent count | 6/6 |
| Native timestamp-only SI suffix / linked Forget record roundtrips | 10/10 + 10/10 |
| Distinct shorter native SI updates | 9/9 |
| Numeric reference output rows, identical to independently decoded evidence | 29/29 |
| Pinned source bytes unchanged | yes |

There is no benchmark or crash claim. The sample has 512-byte clusters,
not the target 4 KiB-cluster registered-WAL profile. The native transaction
table is absent in both reference checkpoints, so Transaction entry wire
encoding is tested only on separate synthetic in-memory units. The same
distinction applies to the bounded 40B ordinary-file SI action example.

## Next milestone

A separate LFS **reservation/layout planner**, without writing a log,
would consume a verified current checkpoint/ring state and produce a
bounded proposed record-span, next-LSN and retention calculation. It
must not infer reusable pages from whether they contain zero/FF bytes,
move the oldest-LSN frontier past any referenced live home update, or
treat the highest tail header as a generic recovery rule. Test static
layout arithmetic at native page boundaries and reservation exhaustion.
Before integrating an active writer, obtain the #75 independently
generated 4 KiB-cluster initialization/ordinary open/close reference and
verified producer publication semantics. Strict/Witness and the bounded
DATA-only experiments remain unchanged.
