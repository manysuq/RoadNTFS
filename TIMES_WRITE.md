# Explicit SI timestamp updates with undo/redo validation

Opt-in experimental journal mode supports `futimens` / `utimensat` on
ordinary non-root regular files and directories whose standard-information
attribute is a single checked resident 48/72-byte value. `UTIME_OMIT`,
`UTIME_NOW`, 100ns quantization, VFS permission checks, pre-1970 times and
the VFS supported-range clamp (minimum 1601-01-01) are handled. Creation
time, file contents, filename/index duplicate values, ACLs and all other
bytes are unchanged. Named/unsupported flags, attributes with lists, and
unsafe overlapping metadata blocks explicitly refuse. Explicit timestamp
updates only; automatic access time changes disabled because this prototype
does not persist per-read atime. Same-length data overwrite deliberately
does not update SI timestamps; supported size changes and rename publish
the exact disk SI value to live inode mtime/ctime.

Kind26 plan [dirty-flag MFT block, target FILE block], mask in header offset,
save both original/new blocks. The selected SI values and new ctime are
reconstructed from checked NEW log bytes, applied independently to saved OLD
records with valid USA, and compared byte-for-byte before recovery. Current
physical blocks must be exact old/new mixtures. The shared global metadata
ownership audit also proves old-overlay exclusive mapping before replay.
Existing durable dirty/commit/clear ordering remains unchanged. This is
our reserved-file journal, not native NTFS journaling.

Evidence: 64/64 non-ignored Rust host tests (+ one fixture-specific DOS
test ignored here), including 72 simulated fault combinations and explicit
timestamp selection/range tests; native guest RO and immutable image SHA
PASS. QEMU smoke real futimens/utimensat, VFS minimum clamping (not a
false claim of refusal), 100ns quantization across a negative Unix timestamp,
omit/now, nonowner rejection, resident promotion, allocated rename/cache
mtime+ctime, directory timestamps, clean Rust/native stock reopen exact.
All eight observed actual write ordinals, not-published/PREPARED/COMMITTED,
interrupted rollback and engineered torn/impossible history; independent
raw entire-image oracle reconstructs only SI timestamps and resealed USA,
dirty flag; native stock remount exact. No host loads/real devices.
