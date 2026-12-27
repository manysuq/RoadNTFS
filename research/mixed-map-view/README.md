# A fixed writer must follow the actual complementary NTFS mappings

Successful *whole-file* exchange happens to alternate the physical target
with layout-epoch parity. That ceases to be true the first time only some
pages move. The epoch still orders mapping versions; it is not an address.
The target and its reservation must cover two qualified physical extents
exactly once for each logical cluster, on opposite sides.

`map_view.h` observes both current native DATA runlists under this narrow
fixture geometry (4096 logical pages, 4 KiB/cluster). It translates them
to a 512-byte target-side bitmap and checks each physical address in a
fixed write plan against that view. It never trusts a bare bitmap as proof
that the file owns blocks. The caller must separately prove native
FILE identity/sequence, allocation, and lack of an unrelated owner.

The experimental F descriptor in this branch carries the current observed
512-byte view at offset 256, alongside its existing fixture cookie, identity,
logical range, epoch and old/new data images. The selector binds that complete
prefix. A cold F validates its carried view against current native metadata.
That is necessary because several ordinary F transactions can overwrite both
old S slots; a previous S descriptor cannot be a permanent source of truth.
Each F-only operation leaves both the layout epoch and view unchanged.

**What is and is not integrated:** The existing S operation in the grouped
fixture still exchanges the *whole* target; its current global auditor does
not admit a partial S image. The separate range study (#20) implements
partial ownership. The mapping adapter here is verified on a real clean
partial image from that study. It does **not** make its marker layouts
interoperable, create a second active ledger, or claim a kernel F-write on
that partial image. One future mixed selector must authoritatively choose
S or F and revalidate the corresponding native view at every cold handoff.

## Ordinary checks

    python3 -B research/mixed-map-view/test_map_view.py -v
    python3 -B research/mixed-map-view/native_view_probe.py CLEAN.img CLEAN-manifest.json
    python3 -B research/mixed-grouped/group_gate.py split

The image probe only opens a regular 128 MiB synthetic file read-only. It
decodes the actual FILE records/runlists using NTFS mapping pairs and USA
fixups and checks all 16,378 overlapping in-bounds windows of 1–4 pages
against the compiled adapter. The SHA256 is checked before and after the
read. [Recorded positive result](actual-positive.json): at epoch 2 the
only target-side-one VCNs were 2999 and 3000. At VCN 2999 the native
target used LCN 7200; parity would have chosen LCN 19895, the reservation.
This is a demonstrated mismatch for a hypothetical parity-based integration,
not a write of incorrect data by either existing fixture.
