# Measurement-only Standard mount phases

Base `1ba4e29e7d91e432ef8f25f7f6760da253dd17a4`, exact unchanged conditional NORMAL mount-only candidate V2 source manifest. Joint overlap demonstrated actual joined read-only validators but mixed end-to-end timing; original serial remains default. Need identify cold mount residual bottlenecks before any further changes. Separate diagnostic build adds local monotonic ns stamps inside fill_super, Standard mount, serial/parallel native tail, and separate log/controls/census. No change to parameters, parser, native helper, read sets, checks or active data writer paths; successful return code unchanged. Existing synthetic no-write admission oracle and independent full-image+native readonly assertions remain; monitor markers for exact phase sum and nested bounds. Kernel time excludes outer VFS/guest syscall/open/fstat and is not end-to-end mount benchmark. Profile instrumentation and extra print overhead mean no direct timing comparison vs prior production candidate, no default change, no strict/recovery claim. Candidate V1 manifest SHA `8f1201fed27f48d208d20099f373b5eec3103f17596594ee971335f4840d6e43`.

## Results

Signed exact v7.3.8 Kbuild module SHA `83efff4a9cd51c12364f1315e2ff1ec1542dad26946d18acaf4224393f6da97c`. No new stack frame warning. 14/14 actual synthetic admissions with no writes, whole raw fixture unchanged and separate native readonly oracle. One startup sample excluded because the guest did not mirror the new diagnostic printk tags; preserved raw output, module unchanged, guest-only marker reprint added and verified byte-exact against original. Independent phase sum/nesting and exact prior admission assertions passed. Three fresh same-fixture pairs per density, alternating arm/density order; smoke excluded from medians. These are kernel internal diagnostic phases, not production/end-to-end benchmark. Median ms:

| phase | sparse serial | sparse joined | dense serial | dense joined |
|---|---:|---:|---:|---:|
| fill_super total | 60.71 | 50.75 | 72.61 | 66.00 |
| parser/root info | 6.54 | 5.25 | 5.14 | 5.33 |
| UpCase read | 7.46 | 7.81 | 7.96 | 7.74 |
| enrollment bind | 7.26 | 6.99 | 7.09 | 6.90 |
| Standard tail | 33.87 | 23.87 | 48.15 | 39.37 |
| - native log | 18.33 | 22.11 | 17.06 | 19.02 |
| - initial controls | 8.50 | 11.80 | 7.72 | 9.57 |
| - native census | 7.20 | 7.00 | 23.19 | 24.90 |
| - cold MFT capture | 1.95 | 1.92 | 10.50 | 11.35 |
| - cold census save | 0.19 | 0.23 | 1.65 | 1.66 |

Overlapping phases and independent medians do not sum. One dense serial census save outlier 48.74 ms (vs 1.65 median); likely VM backing variability, not justified to optimize based on one sample. Native log remains large, prior wider-window candidate mixed; no rerun. Dense capture needs complete native raw bytes and current bounded waves. UpCase phase is a consistent 7.5-8 ms serial cost in both densities and both arms, currently 32 native file reads with record parsing and synchronous 4KiB cache reads per call. Initial control capture is another consistently serial 7.7-11.8 ms. Next experiment: exact bounded UpCase plan from the native parser, one record decode and complete 32-page checked coherent cache read group; independent original scalar byte shadow, no validation removed, pre-submit fallback unsupported shape, fail after submitted I/O error. Initial control wave separate only if proof and data justify. Do not remove mandatory initialization, ignore malformed record/status, promote default, or promise strict protection.

Raw results and source/manifest in Library `libfile_fde3_f-e4dd973377b08191b44756cd38cfdf06_7fcb90b2e6a8819190102869daee5a3b`, SHA `5daa611f0ea49bee40698b002824234b5fc33d06d132f9ccf4c9ce8c12def2f9`; normalized result SHA `f74583fd8174e66b558f3b48f9357e2d59f985f233aa1c71f7431cc68ff43968`.
