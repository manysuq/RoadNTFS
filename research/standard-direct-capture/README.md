# Direct Standard: live read-only capture gate

Separate bounded prerequisite. The full #74 gate stays intact; the supplemental
#82 authority will be exercised against actual native mapped coherent block
reads under the mount serializer, with an external trusted initramfs SHA pin.
No writer is enabled by this checkpoint. The existing modes are unchanged.
