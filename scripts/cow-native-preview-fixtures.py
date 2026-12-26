#!/usr/bin/env python3
"""Create only the named private regular-file fixtures for RAM-only tests.

Requires native ntfs-3g mkntfs/ntfscp. No mounts, root, devices or edits to
the source seed. Fails if fixture directory already exists. The test binary
never writes these images; transformed native MFT records exist only in RAM.
"""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess

root = Path(__file__).resolve().parent.parent
assert root.name == "rust-ntfs-kernel-cow-preview" and os.geteuid() != 0
d = root / "tmp" / "native-cow-fixtures"
assert shutil.disk_usage(root).free > 10 * 1024**3
d.mkdir(parents=True, exist_ok=False)

def exclusive(name, data):
    p = d / name
    with p.open("xb") as f:
        f.write(data)
    return p

def tool(*args):
    subprocess.run(args, check=True)

def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def regular(p):
    s = p.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    assert p.resolve().is_relative_to(d.resolve()) and s.st_size == 64 * 1024**2

def cp(src, out):
    regular(out)
    tool("ntfscp", "-f", str(out), str(src), "/" + src.stem + ".bin")

def payload(n):
    return bytes((i * 19 + i // 4096 * 7 + n) % 251 for i in range(131072))

a = exclusive("target.payload", payload(9))
b = exclusive("pool0.payload", payload(57))
c = exclusive("pool1.payload", payload(123))
p = d / "contig.img"
with p.open("xb") as f:
    f.truncate(64 * 1024**2)
regular(p)
tool("mkntfs", "-F", "-Q", "-s", "512", "-c", "4096", str(p))
for x in (a, b, c):
    cp(x, p)
print("contig", digest(p))
source = root.parent / "rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j/seed-32/volume.img"
assert stat.S_ISREG(source.lstat().st_mode) and source.lstat().st_nlink == 1
before = digest(source)
assert before == "3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961"
p = d / "fragmented.img"
with p.open("xb") as f:
    with source.open("rb") as original:
        shutil.copyfileobj(original, f)
regular(p)
for x in (b, c):
    cp(x, p)
assert digest(source) == before
print("fragmented", digest(p), "source preserved", before)
for p in (d / "contig.img", d / "fragmented.img"):
    tool("ntfsls", "-a", "-i", str(p))
