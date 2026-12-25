# Ordinary readonly mount startup: verified table read and batched metadata IO

Base b75f205 module SHA256 bfce79bd2ff42a2691fa37451f18969e7cf90e9f97e18582ab371ce2f5b7e668. Single verified table mapping variant 6b90bd6 SHA d0a54cf62e1fb745cf20d419e750b565fb763eb0f5416f710acf803af7fb5a3b. Old mount reparsed the same $UpCase FILE record 32 times (4KiB calls). Readonly mount can use one bounded128KiB call through the exact existing mapping and table validator. Mutable mount retains original 4KiB loop.

Readonly contiguous requested metadata IO uses up to32 referenced buffer heads in a bounded batch. No speculative beyond-request data beyond normal sector rounding. Explicitly wait_on_buffer for every submitted buffer before any check/release; if any not uptodate, return EIO and do not retry failed IO. Initial no-fault mount test exposed incorrect assumption that kernel bh_read_batch waits; fixed the wait semantics, repeated all benchmarking and actual faults. No host loads/mounts, only isolated synthetic regular images.

288 matched samples, 3 same-guest boots ×8 balanced rotations ×4 drivers ×3 workloads, all exact data and entire image SHA unchanged. Medians ms (base / single / batch / native) and guest read sectors:

| Workload | Median ms | Read sectors base/single/batch/native |
|---|---:|---:|
| Cold mount | 11.847 / 11.944 / 9.832 / 18.540 | 296/296/296/432 |
| Cold stat1200 | 47.416 / 47.883 / 47.191 / 126.798 | 3512/3512/3512/3288 |
| Cold small1200 | 69.906 / 69.023 / 69.632 / 118.587 | 3496/3496/3496/880 |

Actual mount gain 1.202–1.238x each boot, native/batch about1.89x; identical sectors for all Rust variants. Single parsing change alone did not show robust gain; enables full requested read batching. Post-mount stat/small essentially parity with baseline, native comparison remains workload-specific.

Actual block error first/middle/last UpCase sector (once and permanent, six cases), valid no-fault control: every EIO correctly refused mount and full source SHA unchanged. Host parser 108 pass/2 ignored incl full-table FFI cap, normal RO smoke, readstress including errors, sector, attrlist, compression, statfs, mftlist, streams actual VM suites all PASS.
