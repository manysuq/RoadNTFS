# A fixed-home and an ownership-exchange write under one durable decision root

This is a fixture-only kernel experiment, not a feature enabled by default; it does not attach an unmodified old fixed-WAL implementation beside an old swap writer. It runs two admitted VFS operations against a fresh synthetic 128 MiB NTFS image: S changes ownership of a whole 16 MiB extent; F journals one 4 KiB aligned page of the *current* logical target, at logical page 123. A real inode read path, regular pwrite/fsync, native on-disk MFT/volume bitmap validation and Linux ntfs3 clean handoff are involved. No filesystem driver runs on the host.

One new 4-copy selector (two banks, two copies each) owns the transaction sequence, attempt number, operation type and **mapping** epoch. Both S and F advance transaction sequence and attempt; only a successful S increments the mapping epoch. The private control file and bank geometry are unchanged, but the selector magic/version is distinct: a seed must be explicitly created for this branch. Existing typed legacy selectors are refused rather than silently downgraded. Every surviving decision must be reachable, and every pair must fit one history, including when the intermediate decision is absent. Missing both newest replicas or hardware lying about barriers is not covered.

The S payload is verified in ACTIVE before replay, never assumed eternally immutable after S CLEAN. CLEAN certifies resolved mapping, not a permanent old user-data digest. F follows:
1. Under inode and mount exclusion, reload the selected CLEAN, re-open current native FILE/sequence/DATA and prove all allocated owners. Re-derive the physical page from the logical offset. Do not write to the captured address of a retired map.
2. Write old and new full-page images inside the independent/inactive nine-page descriptor bank, with canonical header and location/identity/epoch fields. Fence. Publish FIX_GUARD and fence; set/flush primary and mirror native dirty flags. Old target remains authoritative.
3. Publish FIX_ACTIVE and fence. This selects the new page. Subsequent cuts recover new; it does not by itself mean the caller observed ACK in this synchronous prototype.
4. Re-derive the exact current logical/physical plan before HOME. Write/fence, read and compare the new HOME. Publish FIX_CLEAN and fence; clear/fence native dirty flags. Only now may this fixture return from pwrite; fsync is checked separately.
5. On mount, validate the entire descriptor, current MFT groups, owners, guard and bitmap before selector repair or any mutating replay. GUARD retains the old page and publishes FIX_ABORT. ACTIVE accepts only old/new 512-byte mixtures at that qualified data page, then replays new. Only a missing current replica is repaired; a healthy one is not rewritten just to warm the pair.

The old/new *user* page contents are received from the application and are not an attacker-resistant signature. CRCs here detect accidents. An administrator with raw access can change/observe disk data; the reserved previous payload is not confidential to privileged or native raw readers. Native dirty flags are advisory mechanisms, not enforcement against foreign force mounts. Windows dirty interoperability, ACLs across OSes, generic arena-format bridging, arbitrary file/offset/resize, asynchronous writes and general stale reader scheduling are not qualified here.

## Reproduce

Use the signed kernel/QEMU/tool environment used by the typed ownership fixtures, then run `python3 research/mixed-typed/mixed_gate.py`. Optional `shared smoke` or `split smoke` runs the clean cold handoff only. The driver is built in a private temporary directory and all guests use private regular synthetic images only. The limited fixed capture verifier derives from the independently qualified single-op logical ticket in cloud/fixed-plan-revalidation. Timing, production feature parity and hardware/media power failure are not claimed. A nine-page envelope and multiple full fences for a single 4 KiB payload are a deliberate qualification control, **not** a small-write speed optimization.

In the split-layout guest the checked fixed 4 KiB pwrite+fsync actually submitted **160 × 512 B = 80 KiB**, measured from /proc/diskstats with no other guest writer. This matches the long qualification envelope (9 descriptor, 2 GUARD, 2 dirty guards, 2 ACTIVE, 1 HOME, 2 CLEAN, 2 clean guards, measured in 4 KiB blocks). Exercise multientry compression/group commit and amortized guard lifecycle separately before using this as a general small-write policy.

## Selector checks without a VM

Run `python3 -B research/mixed-typed/test_history.py -v` on Linux with a C
compiler and zlib development files. The test compiles the selector from
the generated guest header and supplies four in-memory pages. An independent
enumeration of up to four attempts with two sample descriptor digests gives
321 distinct decisions and 51,360 unordered pairs. The suite also checks
single decisions, interrupted publication in either order and the attempt limit.

Each completed attempt used two records on abort or three on commit. For
`k` prior attempts and mapping epoch `e`, the prior record count is between
`2*k + e` and `3*k`. At least `e` attempts committed an exchange. Add one
for GUARD, two for ACTIVE or abort, or three for a successful terminal record.

A partially replaced bank may hold sequences 3 and 5 together. If sequence
4 is missing, a fixed commit at 3 cannot explain epoch 1 at 5 on the second
attempt. An exchange commit at 3 can. The selector checks both transitions
through the only possible intermediate phase before any repair. Recovery
uses the newest surviving record. It never writes a guessed intermediate
record. The full guest gate exercises both cases at cut 32 and checks that
a second mount after successful replay leaves the entire image unchanged.
