# Experimental full-page replacement in pipelined native HOME retirement

**Unverified candidate, default disabled.** Only ordinary disposable QEMU
images may use this laboratory module. No host installation or real volumes.

Every acknowledged DATA page in the preceding selection remains represented
by its immutable old journal bank until the next publication. The succeeding
bank always writes its complete descriptor, all DATA postimages and native
SI postimages. An old DATA HOME write is redundant only when a fully validated
new postimage covers precisely the same physical address, owner number,
sequence and logical page. The old bank remains intact during staging; the
unchanged pair of persistence boundaries still separates the proposed bank
and surviving HOME writes from publication, and separates publication from
the acknowledgement. Native SI HOME and final clean drain are unchanged.
No cold activation/recovery path is enabled or claimed.

For N nonoverlapping updated data blocks the full DATA WAL architecture needs
N journal + N eventual native writes, plus headers, selection and metadata.
Even if every new epoch overwrites the same pages, each still needs the two
publication persistence edges. This candidate affects actual native HOME
bytes for exact replacement, not durability or required mutation visibility.
