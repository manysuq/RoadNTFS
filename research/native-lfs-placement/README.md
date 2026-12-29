# Native LFS placement / conservative reservation (pure research)

Follow-up to #76. Deterministic arithmetic only, no LFS producer, no I/O, no replay, no kernel/default changes. A placement is not a storage commitment; caller-provided roots are not proof of durable publication or of completeness of outstanding references.
