# Reuse validated unnamed DATA during ordinary parser reads

Base a2f7fb1 module SHA256 1bbccd3c930b4244f21f293a44bb2a93e9e55725d760d755bdb4523aca82092e. Keep the existing strict DATA observer (metadata flags, SI timestamps, FILE_NAME/nlink/DOS checks, duplicate/malformed attr rejection). Return its already validated borrowed DATA attribute on demand; read_file and FileMapping construction no longer repeat the same strict attr traversal. No extra FFI or skipped check, no retained reference after call. Existing fixture test verifies returned attribute exact raw bytes and flags against original strict helper.

162 untraced warm-block/reclaimed-dentry CPU-control samples, 3 same-guest boots×6 rotations×3 drivers×3 workloads, zero actual disk sectors read in all timed phases. Medians ms (base / reuse / native): common1200 23.511 / 22.994 / 35.898, 1.006–1.038x per boot; varied1200 23.278 / 23.036 / 35.287, 1.006–1.030x each; longprefix200 4.538 / 4.447 / 5.984, mixed per boot. Small CPU gain with common and varied names.

864 ordinary sequential/random cold/warm samples, 3 boots×6 rotations×3 drivers×16 workloads, all exact metadata/data and unchanged raw SHA. Common sequential cold stat52.007→48.462ms (1.027–1.069 each boot), native132.248; common random cold small83.299→82.251 (1.002–1.036 each), native120.580. Other workloads mostly near parity/mixed; several warm medians slower, no claim of improvement there. Actual sectors identical for baseline and candidate. Total1026 valid measured samples.

Host parser 108 pass/2 ignored, normal RO smoke and readstress including actual I/O failures/unmount PASS. Existing validated DATA result reuse is a small general CPU-side improvement, no production safety claim.
