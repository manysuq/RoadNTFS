# Experimental kernel ordinary DATA redo: M2 synchronous gate

Independent non-hardlink checkout d320057 (verified batch old/new DATA
baseline and static/adaptive group; main 1676649 untouched). New kernel
Rust/C code, not standalone std or Btrfs model. Explicit separate
experimental_redo / experimental_redo_init only, no old undo flags/format
mixed. Default and old modes unchanged except deliberate rejection of
active incompatible redo sharing. Read-only default. Do not mount real
volumes. Native NTFS $LogFile and Windows dirty-log interoperability
NOT implemented.

New preprovisioned contiguous initialized .rustntfs-journal exactly
(2 + 8*(32+2))*4096 = 1,122,304 bytes, new RNTFSR02/RNTFRD02/RNTFRC02
magic. No implicit init or conversion of existing 256 KiB undo format.
M2: ordinary fixed-size initialized nonresident DATA, checked old path
plan/owner/sequence/allocation; resident/growth/append/truncate/namespace
mutations refused. Mounted async mixed modes not supported. Reader/write
serialization, no mmap/splice, same page invalidation as prior.
Kernel no-allocation Rust redo State in zeroed separate C-owned
workspace; durable payload/descriptor then durable marker, only after
that home complete targets and flush, then alternating durable tail.
All pending records checked before any replay, independently reconstructed
map+owner, exact logical plan. Repeated recovery idempotent, retain old
tail until durable new tail. No early ACK/async worker in this gate.

## Verified actual driver

- Full kernel Rust tests 123 passed / 0 failed / 2 historical ignored,
  including two new ring wrap/cut models. First fresh checkout invocation
  lacked untracked synthetic fixture images (11 fixture reads failed);
  copied exact existing disposable fixtures with reflink/normal copying,
  not hardlinks, then entire suite passed. No original mutations.
- Kbuild Arch 7.3.8-arch1-1 successful. Exact verified module
  tmp/binaries/redo-m2-verified.ko, no host load/install.
- scripts/redo-m2-test.py real QEMU guest suite, only guarded private
  regular-file NTFS clones in this checkout, 768 MiB RAM/2 vCPU/CPUSET8-9.
  Explicit new redo mount, 8192-byte partial pwrite at offset13,
  fsync, exact whole-file, clean reopen, stock native ntfs3 RO reopen,
  normalized entire raw image identical except exact requested user bytes
  and reserved journal.
- Actual old/raw/RO/new-zero/mixed mode refusals; same-active-SB incompatible
  raw/undo/reinit refused, exact matching shared mount accepted;
  anchor hidden, metadata create, resident write, growth, truncate,
  append, mmap and splice refused.
- Four actual QEMU WRITE EIOs then abrupt guest-only cut without sync:
  payload and commit-marker errors recovered exact old;
  home and tail errors recovered exact committed new.
  All returned EIO and latched subsequent read/write/fsync. Recovery
  guest reapplied durable commit when appropriate and independently
  native RO read all bytes; entire raw nonjournal image exact.
  Peer independently checked fault.conf offset vs actual reported sector
  and intended phase, CRC/tail and whole raw expected digests 4/4.
- Exact logs tmp/redo-m2-suite.log (REDO_M2_SUITE=PASS), private fixture
  directory tmp/redo-m2-suite-7x_9bf2w and individual guest logs preserved.
  Raw images are disposable test files. No physical hardware power loss
  proof or universal NTFS geometry support. No performance claim at M2.
  Existing native benchmark target is separate prior 128KiB O_DSYNC
  pwrite+fsync+syncfs matrix, not same as this correctness suite.

Next gate: separate explicit async mode, immutable preallocated committed
postimage cache, coherent read/RMW, ACK after marker, controlled worker
home/tail checkpoint and sync/error/lifecycle gates. Must prove actual
success cut before home checkpoint, background EIO after ACK, partial
overlay and native exact; only then measure matched native performance.
