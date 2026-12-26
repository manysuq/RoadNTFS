# RoadNTFS independent final overnight gate — 2026-12-27 06:49 local (UTC+10)

## Recommendation

Keep the previously qualified hardened packed v1 kernel candidate as the practical baseline. All v2 shadow variants remain separate explicit incompatible-format research candidates; no migration or replacement justified by timing. No host disk, host mount, kernel install/load, or original master modification in this work. All actual write, power-cut and fault tests used disposable synthetic regular-file QEMU clones. Native ntfs3 is faster in the matched strict workloads; it is not shown to provide the same full-DATA old-or-new guarantee. Do not equate clean native readback with Windows automatic private-log recovery or production readiness.

## Strongest qualified baseline (v1)

Source rust-ntfs-kernel-packed-final, core d8080ef177866d4725c062b01892d82f2f2e6caa, docs c8f827ec5df89f9ea1611b6c6eee3f47128ce36a. Normal module SHA 231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632. Full160+2 old ignored, clean Kbuild, 75 private actual stages repeated. High-entropy 192/192 exact matched (96 explicit O_DSYNC+pwrite+fsync+syncfs; 96 O_DSYNC-only), each final close/unmount HOME drain included. O_DSYNC-only CSV 8d8031a3f8061a5a9d4ebc2bd6d133134bb2496e51e738972ada9dcc285dc8e0.

| Workload | Layout runs | adaptive/native paired sustained | median adaptive/native ms |
|---|---:|---:|---:|
| small | 1 | 1.315 | 166.30 / 127.02 |
| small | 32 | 1.327 | 171.37 / 129.95 |
| wide8 | 1 | 1.448 | 194.40 / 131.58 |
| wide8 | 32 | 1.239 | 193.73 / 154.11 |
| partial | 1 | 1.394 | 184.41 / 133.44 |
| partial | 32 | 1.323 | 186.21 / 143.78 |
| serial | 1 | 2.212 | 125.42 / 56.81 |
| serial | 32 | 1.705 | 128.90 / 75.78 |

## v2 shadow witness then CPU tuning

Witnessed shadow retirement safe only when old complete epoch prefix is covered by independently durable retained exact full postimages; alternate tail carries required suffix fingerprint chain, missing/corrupt required cert/header/DATA fails closed. Draft is never coverage. Warm selected-tail stabilization before replay/reuse, final ordinary HOME+FF+tail drain. Actual standalone/fused four persistent tail/cert outcomes, raw/no-positive-write refusal and native exact independently checked. Source 0abbc612 normal 3c794739…; 240 exact O_DSYNC-only CSV 5b0514d98a7bc9ff5498a52aa9bb4c1b92f677c88f866eaf1b4237f0295c4a04. Fewer sectors but slower overall; no promotion.

Reverse frontier d8c76ae921d133dddfc9477cac9c76657fca2478 (54,225 exhaustive +20,000 deterministic mixed histories and 174+2 full tests; exact normal/delayed/max actual; normal 9f94b37e…). Native CRC narrow packed-local kernel library source 0a01b43, exact same-v2 reciprocal software/native raw and CPU dispatch proof. Coherent distinct emulated Nehalem correctness guest flags4 optimized1; all matched default QEMU flags0, no hardware speed claim. Combined source b5b3f4b7 normal a3bb81d8… independently all actual gates; 360 exact matched CSV 5c77c47fe0a6bb399306b39f19bafbc7362009b15bd59f70eb9f6615127453e0. Adaptive tuned/old paired ratios .939–1.034 and fused tuned/old .972–1.053, mixed, no robust overall CPU gain; shadow remained slower.

## Off-lock exact proof final experiment

Code integrated 5420a68 (Rust e9789d3; C worker 66709ff; exact guest/bench 5420a68). Full178+2 historical ignored, clean Kbuild, normal module 75719ea0137e94e49e15772226fc18d430559a875bb02f4508e8d0cc08e89996; distinct delay module cee865238b14711588c5c2b757b8d8762ed6cfc5b497033f3f0df483e72613ea never timed. Independent normal qmbng93g/delayed z01bkvju raw verifier e83d64e PASS: capture original A/B including exact headers+payload outside live writer, actual C durable ACK while proof outstanding, witnessed tail retires A while B mandatory/C optional exact, original HOME unchanged. Five phases [72,8,72,8,8] sectors and FF0×5. Exact tail sector17224 WRITE EIO after C, all three certs retained; warm final FF−5 stabilizes selected frontier before HOME; disjoint ordinary HOME fallback [72,8,128,8]. Native full drain exact. Scratch and snapshot private initialized, relock full captured equality incl covering suffix and tail, later appended live suffix allowed; no draft/free reuse/retirement before usual durable publication.

Final 240/240 distinct rows (6 rounds × 2 layouts × 5 workloads × 4 modes), all O_DSYNC-only, identical high-entropy inputs, normal module/seed hashes, exact logical maps/raw/native final drain, no fallback errors, no simultaneous other work. CSV 8832580ef12ce0952beaf486a723ef96d322641b9a32bbd90744603e8b6e9d6e. Actual130 owned captures,118 witnessed retires,12 no-cover ordinary HOME fallbacks,103 durable epochs ACK while proof outstanding (not original member count). Disjoint walk zero shadow. Paired ratios below <1 favor shadowasync; each row 6 matched rounds.

| Workload | Runs | Async/sync shadow | Wins /6 | Async/adaptive | Async/native | Adaptive→async sectors | Adaptive→async p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| small | 1 | 0.999 | 3 | 1.010 | 1.362 | 1464 → 1412 | 9.54 → 13.04 |
| small | 32 | 0.992 | 4 | 0.989 | 1.330 | 1472 → 1384 | 11.44 → 11.39 |
| wide8 | 1 | 0.984 | 3 | 1.029 | 1.435 | 5192 → 4688 | 12.97 → 12.24 |
| wide8 | 32 | 0.940 | 5 | 0.984 | 1.289 | 5192 → 4672 | 12.77 → 11.83 |
| partial | 1 | 0.994 | 3 | 1.029 | 1.451 | 3960 → 3576 | 12.22 → 12.70 |
| partial | 32 | 0.957 | 4 | 1.029 | 1.339 | 3960 → 3580 | 12.45 → 10.52 |
| serial | 1 | 0.933 | 6 | 1.018 | 2.272 | 5144 → 4640 | 10.66 → 9.63 |
| serial | 32 | 0.947 | 5 | 1.013 | 1.747 | 5144 → 4640 | 11.05 → 9.40 |
| walk | 1 | 0.990 | 4 | 0.988 | 1.976 | 544 → 544 | 8.84 → 8.35 |
| walk | 32 | 0.998 | 3 | 1.020 | 1.962 | 544 → 544 | 8.32 → 8.53 |

Off-lock proof improves serial vs synchronous shadow (6/6 and5/6) and some latency tails while physical write amplification falls, but overall elapsed is near/slightly worse than adaptive v2, and all 60 actual off-lock native pairs are slower. Preserve well-tested optional v2 experiment rather than claim parity or replace hardened v1. Serial generic strict two durability edges vs native one remains fundamental cost; no silent single-flush or ACK relaxation.

## Preserved research and unqualified paths

- Independent pure cross-process admission model 37f1c821bf5b205a0244f4f53408b532525642da; no production implementation; actual stable accounting context across original callers remains unresolved.
- Independent pure combined frontier model 7d9b1f1f4ca018186bc0e3a45ac533c393038fea, 17/17 and2748 cuts/recuts; no actual new format integration.
- Independent pure strict witnessed shadow model 7bc476327172c05bedb401b5ff16fe5e2b7cb14c (25/25,2440 new cuts/recuts), actual v2 gate verifier ece641e0, native CRC reciprocal/wire/CPU verifier 8e9c512, off-lock actual verifier e83d64e.
- All earlier fixed-slot/group/multiowner/vector/wider ring/packed/fusion/partial adaptive/native COW/buffered research kept in their isolated repos and documents; no unqualified branch merged to original project. Slate canceled by owner; no further work.

At 06:49 local all scheduled heavy work completed; no further new heavy jobs planned before/after 07:00 cutoff.
