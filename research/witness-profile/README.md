# Witness-S artifact lifetime and reusable scratch experiment

This separately generated module uses the same restricted #66 QEMU
registered synthetic clean contract, and the same ordinary 4-KiB guest
writes; virtio supplies **no atomic durability guarantee**. The production
source manifest, original module and regular mount code remain untouched.
The development history begins with [the previous partial
profile](PRELIMINARY.md), then compares the paired clean fast path here.

The original per-write path reconstructs the native predecessor, the
future native FILE, and a checkpoint FILE from pinned origins. It also
allocates/zeros new typed work. Under the serialized, limited S-only
experiment, the accepted predecessor already holds exactly the first
of those constructed objects, and likely holds exactly the checkpoint
as well. The optimization has two linked parts:

* A mount-local idle scratch slot recycles at most one old typed-work
  allocation. The object stays separate from the retained pending
  predecessor, is fully zeroed before reuse, and is destroyed on
  shutdown. Work remains mount-owned under the established write lock.
* Reuse deterministic expected predecessor bytes only if the previous
  S generation is ACTIVE and matches the current epoch, layout,
  immutable mount parser/profile identity and full prior mask;
  reuse checkpoint bytes only with matching epoch, layout, serial,
  tag and full checkpoint mask. Otherwise use the original builders.
  The cached bytes were generated and passed native admission, and
  referenced from the installed predecessor, which is immutable until
  superseded or clean drain. There is no persisted cache or OPEN use.
  The NEW FILE, complete future parser/proof, live HOME checks,
  guard, old destination capture, per-write complete live MFT/bitmap
  census, D replicas, fences and native close remain unchanged.
  The shadow arm regenerates both reused byte arrays and demands full
  equality whenever it would reuse them.

No parallel DATA/decision changes in this patch, no cache of a live
read or proof based merely on a hash, no weakened fallback. This is only
the two-part bounded artifact lifetime experiment. The separate fast
module is opt-in and still refuses the current unsupported durability
contract for real/ordinary use by being confined to the synthetic
experimental profile, not an installed filesystem implementation.

## Reproduce

As described by [#66](../witness-virtual/README.md), prepare a matching
kernel, QEMU, ntfs-3g tools and static C toolchain, unprivileged user,
fresh build directories. Build #63 and #66 with their original scripts.
Build a third disposable source directory using:

```sh
python3 research/witness-profile/fast_stage.py --out "$LAB/fast"
make -C "$RK_SWAP_MODULES/build" M="$LAB/fast" \
    RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
python3 research/witness-virtual/compare.py --strict "$LAB/base/rust_ntfs.ko" \
    --witness "$LAB/witness/rust_ntfs.ko" --fast-module "$LAB/fast/rust_ntfs.ko" \
    --shadow --trials 1
python3 research/witness-virtual/compare.py --strict "$LAB/base/rust_ntfs.ko" \
    --witness "$LAB/witness/rust_ntfs.ko" --fast-module "$LAB/fast/rust_ntfs.ko" \
    --trials 2
```

The same writer measures process CPU on all arms and block service
time from guest diskstats, in addition to the ordinary wall timings,
write/read/flush counts. Shadow is a normal-path functional control,
not a performance arm. The fast arm requires exactly 62 prior and
62 cursor reuse checks per fixture, plus at least 60 recycled scratch
uses, in addition to the byte-exact oracle, native readback and
clean Witness remount. The shadow arm requires the same hit count
and exact reconstruction for every hit.

See PRELIMINARY.md for scope of the earlier incomplete instrumentation.
