# Same kernel module, independently enrolled native files

The mixed module does not have to be rebuilt for each synthetic volume.
In this research mode an explicitly trusted read-only initramfs profile
specifies the expected native volume, registered target, private scratch and
private control. The kernel checks the exact shape and bounds of the profile,
then performs its ordinary native identity, runlist, allocation, record and
control validations. A CRC is a format check, not an authentication scheme
or a substitute for trusting the system that supplies this profile.

Module SHA256:
4e5519b626f10a4bc93b57f583f304c8241736374dd71da3f01a5d73b060c863

Two differently laid out regular-file NTFS images completed four successive
ordinary mounts and eight mixed fsync operations each. The two profiles
produced different digests (9e358e92…62b59 and 492930e4…22661) and changed
native enrollment identities/layout. Both passed the full 128 MiB oracle and
a separate subsequent stock ntfs3 read-only check. No automatic enrollment
of arbitrary devices, cryptographic trust, or interrupted-F recovery claim.
