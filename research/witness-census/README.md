# Fresh grouped exact MFT comparison (clean lab only)

[Lifetime review and design](STATUS.md), [measured result](RESULTS.md).
This separately generated module compares the same live MFT bytes as
#59 and retains full mismatch capture/audit. Both control and candidate
have the #67/#68 improvements. No reference persists between compared
spans or operations. Only the exact eligible current folio/BH contributes
a comparison result; all other states select the original coherent
reader, not a hit. It does not change ordinary production admission,
atomic capabilities or the native decision wire.

Use the same unprivileged QEMU/kernel/toolchain prerequisites as #68.
From a public source checkout and fresh scratch directory:

```sh
python3 research/witness-census/stage.py --out "$LAB/census"
make -C "$RK_SWAP_MODULES/build" M="$LAB/census" \
    RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
python3 research/witness-virtual/compare.py --fast-module "$LAB/census/rust_ntfs.ko" \
    --transport --census --shadow --trials 1
python3 research/witness-virtual/compare.py --fast-module "$LAB/census/rust_ntfs.ko" \
    --transport --census --trials 3
```

All produced images are fresh synthetic regular files. The shadow checks
the entire grouped comparison again against the original scalar path,
not a digest, and also runs the prior native artifact and old DATA/D
shadow checks. The measured candidate and same-module control compare
identical canonical bytes and native group counts. Results are cleaned
with checkpoint.py, preserving a complete marker only when all native
readback and clean reopen checks finish. The persistent source checkout
stores the per-pair JSON and final marker, and scorecard.py generates
RESULTS.md. No raw image, binary, user data or fault case is published.
