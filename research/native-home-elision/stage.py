#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated optional derivative of the #48 source export; verifies all sources."""
import argparse, hashlib, os, shutil, subprocess, sys, tempfile
from pathlib import Path
D = Path(__file__).resolve().parent
BASE = D.parent / "native-owner-cert"
ORIG = D.parent / "native-f-source"
def stage(out):
    manifest = {}
    for file in (ORIG / "source.sha256", BASE / "changed.sha256", D / "changed.sha256"):
        for line in file.read_text().splitlines():
            sha, name = line.split()
            manifest[name] = sha
    def verify(path):
        if path.is_symlink() or not path.is_dir(): raise ValueError("stage directory")
        for name, sha in manifest.items():
            f = path / name
            if f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest() != sha:
                raise ValueError("unexpected source: " + name)
        for f in path.iterdir():
            if f.suffix in (".c", ".rs", ".h") and f.name not in manifest and not f.name.endswith(".mod.c"):
                raise ValueError("unexpected extra source: " + f.name)
        if (path / "Kbuild").is_symlink() or (path / "Kbuild").read_text() != "obj-m := rust_ntfs.o\nrust_ntfs-y := vfs.o parser.o\n":
            raise ValueError("unexpected Kbuild")
    if out.exists() or out.is_symlink(): verify(out); return
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        path = Path(temp) / "src"
        subprocess.run([sys.executable, BASE/"stage.py", "--out", path], check=True)
        subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-s", "-p1",
                        "-i", D/"retire.patch"], cwd=path, check=True)
        shutil.copyfile(D/"retire_home.rs", path/"retire_home.rs")
        verify(path); out.mkdir(); os.rename(path,out)
if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--out",type=Path,required=True)
    stage(p.parse_args().out.absolute())
