# A long-lived native dirty lease is not a last-writer detector

The typed fixed/ownership lab currently marks native $Volume plus its $MFTMirr copy dirty before every mutation and clean after every terminal decision. This avoids foreign normal native RW at sensitive times, but repeats writes/barriers per operation. An experimental exclusive session can keep native guard dirty across many transactions. This directory qualifies the boundary; it is not an implemented persistent session in the generic driver and it does not change $LogFile or native Windows recovery.

## Protocol and fail-closed windows

Only one writer kernel may own the storage. The typed transaction root is the **only** authority for F/S, mappings and data replay. A separate bounded lease is authority for guard lifecycle only. Each transition requiring a clean transaction binds the exact terminal transaction witness. Startup must independently validate both roots, complete volume identity, registered guard/control locations, native MFT/volume bitmap view, and qualified access rights before writes. An inactive logical file digest must not masquerade as proof that no other OS wrote.

* CLOSED: verify fresh canonical transaction terminal and matching witness; both native copies clean. No request may silently clear a native dirty bit.
* ACQUIRE: publish and fence before raising the guard. On an uninterrupted, exclusive opener, dirty primary then mirror, fence both, then publish and fence OPEN. A cold ACQUIRE with either changed native bit is intentionally ambiguous, so refuse byte-preservingly unless independently proven exclusive recovery is supplied. No user-data mutation during acquire.
* OPEN: both dirty must remain stable for the entire session. F/S/abort/replay still require their independent descriptor proof and ordering. The transaction sequence can advance; only a successful S changes the layout epoch. An observed clean/foreign native change while OPEN is not a reason to redirty unconditionally.
* DRAIN: on closing, serialize all read/write I/O and validate current exact terminal, bind its full identity before any native release. Write/fence **mirror clean first** while primary is still dirty. An interrupted DRAIN may repeat this bounded mirror operation, but cannot accept a clean primary or a changed transaction head.
* RELEASE: publish/fence release intent. Only the *uninterrupted* closing owner can now clear/fence primary and publish CLOSED. On a cold RELEASE with both clean and identical terminal, finish CLOSED without writing native flags. With primary dirty, refuse rather than possibly clear someone else's native dirty bit.
* A refusing open can leave an intact acknowledged file and a dirty native flag; it is not an automatic recovery success. Native force mounts, admins/backup, devices disobeying flush, cloned/stale volumes and missing both latest certificates remain outside this model. NTFS flags do not replace block-level exclusive attachment, credentials and transplant/reuse guards. Do not clear flags on a real device based on this experiment.

Run `python3 research/session-lease/session_model.py`: 16 four-operation F/S histories, 240 allowed boundary cuts, 48 deliberately ambiguous refusals, 128 possible native admissions followed by foreign dirty were refused without adopting/clearing their bits, 256 contradictory terminal/pending comparisons refused. This finite model assumes already-stable independent lease/transaction records and atomic native flag observations. It exhibits identical **modeled** evidence for interrupted acquire/release and a foreign reopen; it is not a proof of identical complete NTFS disk histories on all OSes.

## Empirical normal native gate

With the existing RK_SWAP_MODULES / BIOS / QEMU environment run `python3 research/session-lease/native_probe.py`. Six actual QEMU boots, stock Linux 7.3.8 ntfs3, fresh local 128 MiB regular images, no force/recovery flags or host filesystem mounts. Emit the real mount decision, native FILE pwrite/fsync where requested, raw NTFS $Volume and $MFTMirr flags **before unmount**, and a raw independently mapped DATA check. A native reader refusing inconsistent mirrors is not used as a content oracle. Fresh image hashes are compared on refusal.

| Before main / mirror | Action after normal RW mount | Admitted | Observed main / mirror on SIGKILL | Entire image unchanged |
|---|---|---|---|---|
| 0 / 0 | mount only | yes | 0 / 0 | yes |
| 0 / 0 | existing-file 4 KiB pwrite + fsync | yes | 0 / 0 | no, new page verified |
| 1 / 0 | mount only | no | 1 / 0 | yes |
| 0 / 1 | mount only | yes | 0 / 1 | yes |
| 0 / 1 | existing-file 4 KiB pwrite + fsync | yes | 0 / 1 | no, new page verified |
| 1 / 1 | mount only | no | 1 / 1 | yes |

Thus even a completely **clean** pair is not a proof that no foreign writes happened since our last session, and a dirty mirror alone does not exclude stock ntfs3 in this setup. This does not generalize to Windows/other kernels/mount options, guarantee native recovery, or authorize native writes to any real volume.
