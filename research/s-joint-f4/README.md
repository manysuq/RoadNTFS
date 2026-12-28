# RTJ4: one buffered S / F(1..4) decision format

Status: ordinary guest-only functional prototype. Module compiles. Guest qualification is pending on this source checkpoint, do not deploy.

## Space, bounds, and authority

The new tag family RTJ4GEN1/MD01/HD01/CK01 deliberately cannot mount RTJX
media. The synthetic control FILE is a native contiguous allocated **38
pages**, not a raw address reservation. Its full size participates in trusted
registration and the existing native ownership audit. H/D/C occupy 0..11,
12..15 remain zero, registration occupies 16..21, and two independent
generation-parity banks occupy 22..29 and 30..37. Each bank has room for four
OLD and four NEW physical postimages. The selected used prefix is precisely
count OLD then count NEW pages in logical VCN order; unused suffix is ignored
by decoding and is not published as DATA. No on-disk pointer for a DATA
destination is introduced. D kind=1 includes first VCN, exact bounded count,
OLD CRC, NEW CRC (sum), aggregate WAL CRC and the full selected checksum
vector CRC. S retains kind=0 and zero fixed fields.

The chooser keeps the supported S window and only admits F up to the
separately bounded 1..4 preference, on a small-window or already-defined
future capacity condition. All files remain registered preallocated
nonresident with matched partial EOF remainder, no allocation/growth.
Native FILE and SI construction, native proofs, exact current physical
mapping and per-page OLD selected checksum remain mandatory before D.
Each selected NEW physical block (including a composed partial last
block) must match its next checksum vector entry. WAL blocks -> fence
-> replicated D -> fence -> exact native DATA HOME -> fence -> native
FILE HOME -> fence -> C -> fence. An F operation drains any previous
pending S and completes HOME/C before ordinary writeback acknowledges.
No changes to S ordering. Selected closed F decodes count, validates
complete packed WAL checksums, every native HOME block, the exact native
FILE and full selected vector. Unclosed selected F remains unsupported
and is refused. No interrupted-write or arbitrary-device qualification.

Reproduction: generate multi.py --out a fresh directory, build with the same
Arch 7.3.8 / distro rustc toolchain as #55, run positive.py --s-module
against the generated guest module. The exact model checks full physical
images, native SI, both logical files, native bitmap and a clean stock
read-only reopen. No host module load.
