# Kernel CRC32C experiment (default QEMU CPU)

Base 46194cc, baseline module SHA256 47f899f18e756119adea1b15e7aee0babdef20384dce240f7ac3dfca7cbfc43e. Three same-guest boots, six balanced rotations per boot, baseline table/kernel library/native ntfs3, 216 samples. All exact full normalized raw data and independent native ntfscat checks, plus actual journal old-data capture failure and undo replay. No durability/barrier changes.

Medians ms (table / kernel / native): seq128k32 476.190 / 483.575 / 93.948; seq16k64 551.260 / 563.147 / 161.775; rand4k128 1121.781 / 1127.182 / 324.183; partial257x128 1128.943 / 1125.750 / 316.001. Some substantial concurrent-host I/O outliers retained. No robust improvement, so do not adopt unconditional switch on this default guest.
