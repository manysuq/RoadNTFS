# Ordinary ASCII dcache word paths

Base compact-final 32d0090, A/B module SHA256 dd94805b659ca56c5845f6127ea506dd63681899fe00844a95930a465dfc7dc4. Hash validates four complete ASCII bytes per branch and still folds each through the actual volume UpCase table. Compare skips only complete equal ASCII words; any difference/high bit reuses previous per-byte or full UTF16 path. Bounds are checked by remaining qstr length; no change in malformed-name or variable-length UTF8 semantics.

Traced profile for 16,800 warm components: d_hash 7046.49→6281.40µs, d_compare 4350.53→3711.24µs; instrumentation means these are diagnostic, not wall-clock benchmark results.

Three uninstrumented matched guest boots, six balanced rotations per boot, 432 samples. Medians ms (compact-base / word-path / native):

| Workload | Cold | Warm |
|---|---:|---:|
| list1200x3 | 29.102 / 29.280 / 73.553 | 7.595 / 7.594 / 13.272 |
| stat1200 | 34.253 / 32.874 / 59.472 | 6.544 / 6.322 / 5.723 |
| small1200 | 81.825 / 80.905 / 126.252 | 11.023 / 11.310 / 10.340 |
| mixed list/stat4800 | 333.661 / 330.403 / 362.567 | 43.701 / 42.558 / 42.402 |

Cold stat improved 1.037–1.078x in every boot, warm stat 1.029–1.061x, combined warm list/stat 1.023–1.028x. Native combined warm is nearly parity; native warm stat/small still faster. Other medians mostly parity/mixed, including warm small pooled median slower. All exact name/content/count checks and raw SHA unchanged.

Actual native-created 32MiB fixture verifies 38 pairs of cold and repeated warm aliases: 16 ASCII lengths, 16 mixed ASCII/Cyrillic boundary lengths, 255-byte component, empty/one-byte, 400-byte resident, 4097-byte mapped, and different UTF8 length case-fold pair ɐ→Ɐ proven from actual $UpCase. Invalid UTF8 and negative lookup rejected; file identity/content/EOF/canary checked. 108 host tests pass, 2 ignored; ordinary RO smoke, DOS/dirlist and readstress I/O checks PASS.
