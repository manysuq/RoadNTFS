# Kernel CRC32C experiment (default QEMU CPU)

Base 46194cc, baseline module SHA256 47f899f18e756119adea1b15e7aee0babdef20384dce240f7ac3dfca7cbfc43e. Three same-guest boots, six balanced rotations per boot, baseline table/kernel library/native ntfs3, 216 samples. All exact full normalized raw data and independent native ntfscat checks, plus actual journal old-data capture failure and undo replay. No durability/barrier changes.

Medians ms (table / kernel / native): seq128k32 476.190 / 483.575 / 93.948; seq16k64 551.260 / 563.147 / 161.775; rand4k128 1121.781 / 1127.182 / 324.183; partial257x128 1128.943 / 1125.750 / 316.001. Some substantial concurrent-host I/O outliers retained. No robust improvement, so do not adopt unconditional switch on this default guest.

# Adaptive CPU-feature follow-up

The kernel API `crc32_optimizations()` reports runtime CRC32C acceleration. The adaptive candidate uses the kernel library only when the corresponding architecture flag is present; otherwise it retains the original table. Matched QEMU `-cpu max` CPUID explicitly reports SSE4.2/PCLMUL=1 for all three boots; default QEMU reports both 0. An initial hand-picked inconsistent CPU flag combination caused a guest userspace SIGILL before filesystem mount, so excluded as an invalid VM configuration rather than a benchmark sample; no host action occurred.

Additional 216 samples in 3 max-CPU boots; all exact whole images and native reads PASS. Medians ms (table / adaptive / native): seq128k32 540.680 / 561.471 / 101.656; seq16k64 588.224 / 586.105 / 164.630; rand4k128 1167.300 / 1169.931 / 326.043; partial257x128 1193.314 / 1172.592 / 328.286. No robust improvement per-boot. One additional default adaptive boot 72 samples, CPUID 0, exact raw/native PASS; medians 482.822 / 492.574 / 97.123; 570.564 / 555.065 / 161.954; 1132.395 / 1140.589 / 338.329; 1112.160 / 1113.829 / 321.457. Total 504 valid matched samples across both experiments. Large concurrent I/O outliers retained. No production merge recommended; original table remains.
