# Small, preallocated exchange pool (experimental)

The earlier range prototype reserved a second 16 MiB file even for an 8 KiB overwrite. This prototype's second *real native file* is only 256 KiB (64×4 KiB, 1.56% of the 16 MiB target). No cluster is allocated, discarded or given to both files by a successful exchange. It is not a general allocator, writable mount option, or crash consistency proof.

Each of the 64 slots stores either FREE or a target VCN. An occupied slot j exchanges the native target cluster O[v] with the native spare R[j]. An existing binding returns toward O[v] on the next change, a new binding consumes a slot free in the **prior** state. A slot released by the current transaction must never also serve a different VCN in the same transaction. Otherwise DATA could overwrite the predecessor before the new mapping is acknowledged. File size, initialized length and the native free-space bitmap never change.

The two physical roots, the durable slot choice and the file IDs must come from the caller's independent ownership/bitmap audit. **The slot table is not physical allocation authority.** Materializing this representation in the private storage selector and completing an acknowledged kernel writer with recovery are separate work. Normal external ntfs3 mounts require a clean completed checkpoint.

## Kernel-parser admission

`pool_record.rs` returns the next 64 slots and both sealed native FILE postimages *only on success*. Its caller owns output scratch and must discard it on non-Fit. It reads no disk or user pointers. The adapter first decodes and checks **both actual current FILEs** using the production driver's NTFS parser (512-byte USA, 4 KiB clusters, 1 KiB base records, ID/sequence, single link, zero flags, one plain unnamed fully initialized DATA, exact byte lengths and all current VCN→LCN mappings). The initial extents must be disjoint, volume-bounded and fully covered. Foreign data and attributes are not rewritten.

Three distinct outcomes:

* **Fit:** canonical signed relative mapping pairs fit both complete native records. Preserve all unrelated bytes, update the record end / attribute length, reparse every VCN of both outputs, seal USA. The caller still owes independent allocation/alias checks, predecessor durability and normal publication.
* **Capacity:** a valid baseline has insufficient free prior slots, too many candidate runs, or insufficient known-zero FILE slack. A separate fixed-WAL path may consider admission *before accepting dirty data* only after its own complete audit.
* **Invalid:** state, file, field or prior ownership mismatch. Never reinterpret as a policy fallback.

The offline generator uses a fresh 128 MiB regular image, one 16 MiB file, one 256 KiB file and other unrelated records. For each of eight exchanges (30 changed pages, 120 KiB total), it confirms the prior target remains readable after writing new DATA **but before applying native metadata**; then checks both native files with ntfscat, the third file, complete native bitmap and raw out-of-scope bytes. This helper sequentially installs ordinary trusted postimages; it is deliberately not a kernel writer or a power-failure simulation. With `POOL_RECORD_BIN` it compares both complete 1 KiB postimages with an independent Python encoder every stage and checks non-fitting valid proposals. Optional read-only guest checks compare both entire files and exact sizes.

## Reproduce

From the repository root, using your host Rust toolchain, ntfs-3g CLI and the project's pinned QEMU/Linux setup for guest steps:

```sh
q=research/ownership-pool
rustc --edition 2021 --test "$q/pool.rs" -o /tmp/pool-test
/tmp/pool-test
rustc --edition 2021 -O "$q/pool_cli.rs" -o /tmp/pool-cli
python3 "$q/build_record.py" /tmp/pool-record
export POOL_PLAN_BIN=/tmp/pool-cli POOL_RECORD_BIN=/tmp/pool-record
python3 "$q/pool_native.py"              # ntfscat + two actual kernel-parser FILEs in host adapter
python3 "$q/pool_native.py" native       # additionally mount read-only with stock ntfs3 in a VM
POOL_GUEST=1 python3 "$q/pool_native.py"  # disposable read-only RoadNTFS mount & admission preflight
```

The optional host-toolchain overrides are `RUSTC`, `POOL_RUSTFLAGS`, `POOL_PLAN_LOADER`. Guest scripts use the existing `RK_SWAP_*` environment. To serialize a guest with other timings, set `POOL_TIMING_LOCK`. No command accepts or opens a physical block device on the host. A caller may opt in to keeping the generated static stock-tested image with `POOL_FREEZE_DIR`; this only writes fresh files inside the supplied directory, and never modifies a previous fixture.

## Where 64 slots actually fit

The same real parser planned 96 two-page requests per trace on private copies of valid native records. It did **not** execute F or measure wall-clock performance. In the repeatedly reused two-page test and the 16-hot-page test, S fitted 96/96 requests. Sequential disjoint pairs fitted 32/96 (all 64 slots became occupied), while uniformly scattered page pairs fitted only 8/96; the 32-native-run limit arrived well before the physical slots were exhausted. A mixed trace fitted 39/96. See [the classifications](admission-results.json); regenerate with `POOL_POLICY=1` and `POOL_RECORD_BIN`. This is evidence for a legitimate fallback path and against claiming a small reserve universally replaces a full twin.

Both separate positive guest paths passed on synthetic normal data: stock ntfs3 read the exact entire 16 MiB target and 256 KiB reserve (native records with 12 and 9 runs); actual RoadNTFS read both in a read-only mount, generated two exact expected next FILE postimages for a mixed bound/unbound edit, and declined a different valid proposal for lack of FILE run capacity. An independent native-reader check of the clean image resolved all 16,378 overlapping 1–4 page target windows; SHA-256 stayed unchanged. This establishes normal representation and admission, **not** a durable write path.
