# Adaptive bounded readonly MFT prefetch

Base 902abbe, baseline module SHA256 431919646fe78171917c23fee988df517715290d845046915211bc91d291e689. Rust proves the proposed speculative range is inside the initialized MFT and same physical contiguous run (max128KiB). C retains the original32KiB except after two nearby forward record accesses, including cache hits, and rechecks the full proposed device bound. A racy mount-local hint only chooses between bounded windows, never influences mapping or requested bytes. No speculative records parsed. Exact requested record USA/validation and I/O error semantics unchanged.

864 matched samples: 3 same-guest boots, six balanced rotations per boot, baseline32/adaptive/native, common and varied filenames in sequential and complete random permutation order (same 1200 files per workload), stat and small data reads, cold and warm cache. All exact content/metadata and unchanged whole synthetic image SHA.

Cold medians ms (base / adaptive / native), actual guest sectors base→adaptive:

| Workload | Median ms | Read sectors |
|---|---:|---:|
| common seq stat | 55.020 / 47.983 / 128.350 | 3320→3512 |
| common seq small | 81.067 / 71.578 / 125.544 | 3304→3496 |
| varied seq stat | 42.843 / 39.121 / 102.545 | 2888→3080 |
| varied seq small | 72.462 / 67.402 / 103.873 | 2888→3080 |
| common random stat | 51.941 / 52.631 / 59.762 | 3288→3288 |
| common random small | 82.466 / 81.034 / 116.876 | 3288→3288 |
| varied random stat | 45.122 / 45.573 / 46.537 | 2868→2868 |
| varied random small | 74.543 / 73.869 / 105.430 | 2868→2868 |

Sequential cold improvements stable across all three boots (1.06–1.17x); extra192 sectors per sequential workload (~96KiB, 5.8–6.6%), random sectors identical, random times mostly parity. Warm timings mostly mixed/parity, zero actual read sectors in every median. Native cold sequence stat slower here, but native warm stat/reads and some random operations remain faster. No generic performance claim.

Existing host mock had asserted the old 32KiB proposed cap; updated to shared MFT_PREFETCH_MAX128KiB and additionally checks entire proposed window against actual owned RAM fixture. Rerun 108 host tests pass, 2 ignored; ordinary raw SHA RO smoke and full readstress/MFT fault actual tests PASS.
