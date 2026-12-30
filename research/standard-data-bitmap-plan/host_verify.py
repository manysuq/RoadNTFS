#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual staged Standard warm path against a private in-memory model."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rustc',type=Path,required=True)
    arg=p.parse_args()
    rustc=arg.rustc.resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-bitmap-host-') as name:
        t=Path(name)
        stage=t/'staged'
        sp.run(['python3','-B',str(HERE/'stage.py'),'--out',str(stage)],check=True)
        src=t/'host-copy'
        shutil.copytree(stage,src)
        # Pre-existing test-only signature drift in the parent staging chain:
        # WindowMap::parse now takes the explicit tail selector. These old
        # whole-window tests have the ordinary non-tail semantics. Do not
        # modify the staged production sources or hide this adapter.
        orig=src/'native_origins.rs'
        s=orig.read_text()
        for before,after in [
            ('Map::parse(&[0;512],[n,k])','Map::parse(&[0;512],[n,k],false)'),
            ('Map::parse(&updated,[n,k])','Map::parse(&updated,[n,k],false)'),
        ]:
            assert s.count(before)==1, before
            s=s.replace(before,after)
        orig.write_text(s)
        warm=src/'guest_swap_rust.rs'
        warm.write_text(warm.read_text()+'\n'+(HERE/'host_verify.rs').read_text())
        env=dict(os.environ,RUSTC_BOOTSTRAP='1')
        sp.run([str(rustc),'--version'],check=True)
        sp.run([str(rustc),'-Awarnings','--edition','2021','--test',str(src/'parser.rs'),
                '-C','opt-level=0','-o',str(t/'host-test')],env=env,check=True)
        sp.run([str(t/'host-test'),'swap_group_lab::','--test-threads=1'],check=True)

if __name__=='__main__':
    main()
