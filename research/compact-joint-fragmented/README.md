# One joint S/F authority across real discontinuous native extents

The split-record synthetic NTFS seed was actually allocated and grown using
the stock NTFS utilities. Its initial 16 MiB target occupies 3 extents
(VCNs 0,512,2048; LCNs 16896,18448,4201), and its 256 KiB reserve occupies
2 (VCNs 0,16). No address is inferred from a single initial LCN. The starting
basis comes from the explicit reviewed #37 fixture (840ab6f).
This particular experiment still binds that basis at module build time.

Eight ordinary pwrite/fsync decisions (3 S, 5 F) over two sessions include a
partial F crossing original target VCN 511→512 and another crossing 2047→2048
after moving 2047. The actual kernel checks each physical page with the real
native NTFS mapping for the retained owner. Both fresh clean RoadNTFS
mounts and the separate stock ntfs3 reader passed; DATA epoch 8, layout
generation 3. An independent raw oracle reconstructed the two native FILE
records, every target/reserve physical page, all 88 KiB of private control,
and every remaining byte of the 128 MiB regular-file image without changes.
Target SHA256 7d458c2c62d8476d350b0c0d289a05b158ca0423f84e9264d1529c1d7a626cb8.
No new durability qualification at interrupted states, general device support,
metadata coverage or timing claim.

Set FRAGMENT_REF to a detached clean checkout at the stated #37 revision and
run positive.py with the shared test SDK. The old contiguous test's expected
bytes are unchanged; its oracle now expands initial ownership explicitly.
