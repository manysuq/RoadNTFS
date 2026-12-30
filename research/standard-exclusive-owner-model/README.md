# Conditional exclusive owner / invalidation authority model

**Pure architecture and complete finite-state model only. No driver implementation, on-disk format, kernel module, device access, actual write-authority change, or weakening of the current Standard full live validation.** Both recent exact census experiments are retained, but neither establishes a general speed win. A fixed allocated DATA overwrite does not inherently require scanning all unrelated MFT records if the current owner graph is inductively known to stay unchanged; the hard part is establishing that premise, not making a stale cache look valid.

## Concrete blocker on the restored Arch kernel

The signed, actual Arch 7.3.8 test kernel's packaged `.config` contains `CONFIG_BLK_DEV_WRITE_MOUNTED=y`. The current RoadNTFS lab uses `get_tree_bdev`. In the exact upstream [v7.3.8 block device implementation](https://github.com/gregkh/linux/blob/v7.3.8/block/bdev.c), the mounted-write policy initializes from that configuration and bypasses the open-time write restriction when enabled. The [v7.3.8 block Kconfig](https://github.com/gregkh/linux/blob/v7.3.8/block/Kconfig) also explains that restricting normal device opens is not protection against access through underlying storage or other routes, and the boot policy can override the compiled default.

A VFS mount, holder claim or local write mutex is therefore **not** by itself a proof that every current native byte is unchanged since admission. The lab config observation is not a claim about a user's uninspected live kernel/boot policy. No real device, global kernel policy, boot option or user configuration changed. Even a kernel policy restricting ordinary writes is only one part of a complete backend proof.

The rigorous negative result is an indistinguishability argument: if a raw external mutation can occur without a synchronous trusted invalidation or reread, two executions expose the same mount/generation/certificate to the driver while the actual owner mapping differs. A token-based fast path cannot tell which is current. Hashing or sampling the old certificate, polling, or checking only after submission cannot remedy that. The existing synthetic exact-scan experiments also do not claim defense against an uncontrolled raw writer racing **after** a successful scan and before a DATA BIO.

## Proposed conditional contract (not yet a Linux backend)

The backend must explicitly establish a **mediated mutation gate**, not infer it from a holder flag. All potential writes to protected native bytes and all device/geometry replacement or alias paths must be serialized or synchronously invalidate authority under this gate. No unmediated raw writers in the qualified contract. A denied/unproved backend does not receive fast authority; retain the existing full validation or refuse this mode.

1. Acquire exclusive qualification lease, scrub/verify current native metadata, complete owner graph, geometry, bitmap, journal/guard/control and all target allocations using the full existing native proof. Bind an immutable exact owner graph (not a hash) to a unique mount incarnation and nonwrapping generation. Install certificate only after successful full qualification under the same gate.
2. Warm fixed DATA-only admission uses the local certificate, mount incarnation, generation and known target map. Acquire a **DATA publication lease** under the backend gate before deriving or submitting any physical output, and hold it through ordinary completions, successful checked flush and ACK. No protected/native metadata mutation can intersect that interval. Ensure selected physical pages are the current admitted owner and disjoint from all other owners/protected allocations; preserve existing completion/fence/error semantics. No length change, allocation or timestamp/metadata update in this fixed DATA-only path.
3. Before any unknown/protected mutation, synchronously acquire its mutation lease, revoke certificate and advance generation **before the first possible changed native byte**. Block data admission and initial qualification while mutation is pending. Release authority only after mutation finishes; fresh full qualification may install a new certificate if native state is valid. An unknown mutation cannot be silently accepted by merely refreshing a counter.
4. Any error, freeze/remount, device/geometry/incarnation change, ownership breach, generation exhaustion or crash revokes authority. Graceful backend revocation must itself exclude new leases and wait for/abort-and-drain existing publication and mutation leases before exposing any unmediated path. A replacement with no independently proved backend receives no fast authority. Arbitrary asynchronous loss of the enforcement premise during an issued BIO is outside the proof, not a notification that can repair corruption afterward. Fail closed; do not wrap generations or reuse a certificate across mount/device incarnations. After crash/restart the mount-local certificate never persists. Require native recovery and a new full qualification. Checked completion is not stable persistence; unacknowledged writes may have persisted or been lost, successful ACK requires original checked stable fence under the modeled device contract.
5. For general metadata operations, an incremental native owner graph is only a subsequent design: exclusive metadata lease, exact old touched native records/bitmap/reserve verification, independently validated delta against all other admitted extents, atomic in-memory owner graph publication conditioned on actual native journal/metadata commit and recoverability. Unknown writer or malformed delta invalidates, never silently reuses. Native transaction proof and safe Linux backend adapter are not established in this model.

Conceptually a non-copyable authority/lease capability would be tied to the mount's actual qualified backend, not a sysfs integer. The central backend must cover all actual mutation entrances (metadata, raw/block paths, lower-layer aliases, replacement/invalidation, async completion lifetime); a future backend report must prove its capability rather than assume it. No actual live writer change until these premises, the real access paths and lifecycle are separately verified.

## Reference model and inductive argument

[model.py](model.py) defines a four-physical-page native owner fixture with two target DATA pages, one reserve and one protected metadata page; exact metadata tuples include changed owner mapping, invalid alias/bitmap, guard changes and unqualified dirty state. This is a deliberately abstract Standard fixed DATA-only model, not an NTFS parser. State also contains distinct mount incarnation, nonwrapping generation, certificate, exclusive DATA or unknown mutation lease, independent per-page submission/completion state, visible/durable payload, freeze and error latch, graceful backend revocation and unproved replacement. New incarnations on a still-proved mediated backend requalify from scratch; unproved replacements never inherit its capability. Crash explores every subset of dirty payload bits persisting; a pending unknown metadata change may leave old, new or dirty/unqualified state. Generation/incarnation limits are intentionally tiny with terminal fail-closed exhaustion to make the abstract graph finite, not a proposal to use tiny counters in the real driver.

The **independent** full reference oracle checks actual native metadata/owners in every state and every submitted/acknowledged transition. Fast admission and submission do *not* call this oracle; they use only the immutable certificate and gate. The invariant is: a valid certificate refers to exact actual metadata and owner mapping under the same current mount/generation; a held lease additionally proves metadata unchanged throughout publication, disjoint current targets, all completed subsets of submitted, and ACK only after the checked fence. Inductive reasoning for the abstract rules:

- Qualification installs only an exact audited snapshot under an idle exclusive mutation gate.
- No transition that modifies protected/native ownership or replaces device state can leave a valid old certificate: synchronous invalidation occurs before mutation; pending mutation and DATA lease exclude each other; crash/remount drop all old authority.
- Every DATA submit derives only from the certificate whose invariant remains true while the lease is held. An own DATA write cannot change native ownership; the independently checked physical owner is still the target, never reserve/protected.
- Completion alone cannot ACK. Checked flush requires all selected pages submitted and completed, makes their intended payload durable, then releases the lease. Ordinary EIO latches and clears authority with no ACK; unacknowledged dirty payload may persist on crash.
- Unproved backend, invalid/native-dirty state, mount/generation mismatch, pending write, freeze, error or epoch exhaustion cannot acquire fast publication authority.

Actual [complete finite reachable state graph results](results.json), run with Python on Pi:

| Abstract backend | Reachable states | Explored transitions | DATA admissions | Physical submissions | Checked ACK transitions | Violations |
|---|---:|---:|---:|---:|---:|---:|
| Proved mediated gate (including revocation paths) | 80,615 | 574,713 | 2,808 | 7,488 | 2,808 | 0 |
| Unproved backend | 730 | 3,563 | 0 | 0 | 0 | 0 |

All reachable transitions were checked until closure (maximum shortest path depth 29 / 9 respectively, finite abstraction). The mediated graph also includes 290,665 crash transition edges, 14,040 ordinary error edges, 49,210 applied unknown mutations, 9,999 graceful backend revocations and 36,860 unproved replacement edges. Counts are state-graph transition edges, not independent workload trials or numbers of completed transactions. The inductive argument concerns the specified abstract rules; the finite exhaustive result is not proof of kernel concurrency, actual NTFS metadata recovery, all external write paths, or real disks.

Explicit losing counterexamples retained by the model:

- Unmediated or late-invalidated external change reclassifies native page 0 as protected metadata while the same generation/certificate still maps it to target data; the old target no longer owns that page. It must not be possible under the qualified contract.
- Generation recheck merely after an in-flight DATA BIO is too late: even a refused ACK cannot undo a write to a newly protected page. Need a publication lease that excludes the metadata owner change *before submission*.
- Qualification while a preinvalidated metadata writer has not yet finished could certify old bytes at the new generation; the gate refuses it.
- Reusing generation zero from another mount is unsafe, so incarnation mismatch denies admission.
- Graceful revocation while any lease is in flight is refused (the backend must preserve enforcement until drain). Revoking an idle backend or replacing it with an unproved backend clears authority and forbids new fast qualification.
- Completion without checked flush permits loss of unacknowledged data after crash; partial completion, unproved backend and generation exhaustion do not permit ACK/fast authority.

```sh
python3 -B research/standard-exclusive-owner-model/model.py --complete
# Optional depth-limited exploration for development:
python3 -B research/standard-exclusive-owner-model/model.py --depth 10
```

This is the next architectural direction, not a measured speed result. It explains how a qualified fixed DATA-only path could avoid O(MFT size) rescans *under a stronger explicitly enforced backend/owner contract*, while preserving full initial proof and the existing checked write/fence model. On current unproved Arch access paths the existing exact live validation remains unchanged. Do not trade the backend premise for a fast but stale certificate.
