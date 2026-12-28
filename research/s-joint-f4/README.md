# RTJ4: one buffered S / F(1..4) decision format

Status: ordinary guest-only functional prototype. Module builds and the eleven ordinary S/F cases below match independent native postimages. Do not deploy.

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


## Ordinary matched native evidence (ordinary.json)

One .ko SHA256 4d78553c986155b834cc7e548a4fb36a52fa491da3e15acdc98533d3656ca60d.
Two real split/native 3-target-run / 2-reserve-run layouts:
1537/47 pages aligned and 4099/83 matched 777-byte EOF. For each
shape S-only, F1 preference and F4 preference use the **same byte-for-byte
seed** and seven fsync groups/eight pwrite calls. The first F4 window
crosses the original native extent boundary and the last F4 includes
terminal EOF. A five-page window stays S. Both borrowed and staged F4
source paths are exercised. Two additional separately prepared ordinary
cases rewrite a four-page window of which three pages were just
selected from native reserve by the prior five-page S; the existing
selected-coordinate checks and full exact expected image pass.

Two 34-transaction capacity traces dirty four pages every transaction.
The aligned trace: 14 S, 7 F4, 1 S, 2 F4, 1 S, 8 F4, 1 S. The partial
trace: 14 S, 10 F4, 2 S, 7 F4, 1 S. Both have 17 S and 17 F4, with
32 total native-capacity and two actual relative-capacity fallback
decisions. F4 retains the selected physical map and later S exchanges
back to free representational space. The literal model independently
chooses the route from complete relative/native map capacity and verifies
every D and checkpoint, including the actual fallback categories.
No permissive fallback on invalid current mapping or unrelated failures.

Across 11 normal volumes: 140 pwrite, 131 fsync, 140 decisions (65 S,
75 F; counts 19/5/5/46 for F1/F2/F3/F4), 44 Road mount cycles and 11
stock ntfs3 read-only reopens. All **11 complete 128 MiB postimages**
match. Native visible SI mtime/ctime checked per call and cold reopen;
exact target/reserve bytes, partial physical suffixes, native bitmap,
FILE records, control record replicas and both WAL banks verified.
All ordinary writes that attempted to extend current logical EOF were
refused. F4 covers a window up to 16 KiB, not arbitrary 16 KiB writes
crossing five blocks or a generic multi-owner transaction.

Measured sum of seven fsync calls (ms) as an observation of the exact
matched workloads, not a statistically qualified performance ranking:

| layout | S only | prefer F1 | prefer F4 |
|---|---:|---:|---:|
| aligned | 48.26 | 43.48 | 62.39 |
| partial EOF | 54.65 | 53.97 | 58.54 |

F4 is not a speed improvement in this small sample: additional OLD/NEW
control writes, native DATA HOME and immediate checkpoint cost remain
real. Crucial new behavior is ability to complete a four-block overwrite
when S cannot encode its future map, rather than a throughput claim. The
read-only ntfs3 run demonstrates file compatibility, not write throughput.
The new format has no compatibility/migration path from previous RTJX;
no general allocation, growth, mmap/splice/direct I/O, arbitrary-device
or interrupted-write claims. The prior 32-native-run S bounds remain.


## Unchanged wider S path (s-only.json)

Five additional S-only volumes with the same tested .ko and new RTJ4
registration: two aligned content-time tests and three matched partial
EOF cases, including a real **2047-page** S window. All five exact full
128 MiB postimages and native read-only reopens matched; 40 pwrite,
30 fsync, 35 S decisions, 20 Road mount cycles. Thus the fixed route
extension did not truncate the separate large S path. Total: 16 exact
native postimages, 180 pwrite, 161 fsync, 100 S / 75 F decisions,
64 Road mount cycles, 16 stock ntfs3 read-only reopens. Measurement
witnesses use one printk per report to avoid serial output interleaving;
earlier inconclusive attempts with torn text were discarded.
