# Direct Standard: exact live cohort comparison

Separate physically read-only transport candidate after #83. Initial complete
trusted current capture and all #74/#82 admissions are retained. The capture
materializes a bounded immutable physical read plan covering every native
payload byte exactly once. Repeated comparison will reobserve every byte
against the already validated cohort, no repeated hash/copy/decode and no
stale cache certificate. No write permission or recovery guarantee.
