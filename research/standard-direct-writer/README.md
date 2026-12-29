# Direct Standard: bounded dirty-gated native writer experiment

Separate opt-in laboratory candidate after the physically RO #83/#84 gates.
Development checkpoint, no writable qualification yet. Existing frozen-SI
Standard, Strict and Witness modes unchanged; no native LogFile write or
crash-recovery claim. Synthetic exclusive QEMU cohort only, no real disks.

First actual ordinary single-write sparse synthetic QEMU smoke: module built
from a3e6649 (SHA256 814bd7e7b17e21b330f03b7de3eb70fc4b148f324813dbd76f8f2af01637ed26).
16 KiB pwrite, checked fsync, ordinary unmount. Full 128 MiB postimage
byte exact against independent native DATA/SI/FILENAME/I30/dirty guard
oracle, 6 metadata group writes and 3 checked flushes, dirty primary+mirror
set and freshly cleared (USA 2→4), then native ntfs3 read-only reopen and
new Direct clean mount/read/unmount with no metadata writes; full image
unchanged on both reopens. Development smoke only, matched matrix pending.
