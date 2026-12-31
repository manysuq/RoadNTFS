#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Avoid benign kernel INFO interrupting the exact native read-only serial marker.
Only readonly verification guest boot console changes; warnings/errors remain,
timed writer and exact guest return/PASS/FAIL/BUG/raw/native gates unchanged.
Uses exact pinned original harness source and preserves all other logic."""
import hashlib,inspect
def attach(base):
    src=inspect.getsource(base.runvm)
    assert hashlib.sha256(src.encode()).hexdigest()=='05db1eb979fe21729a8306e2d0e52bd4a80f8fceb2171f0acb795dee7369d35d'
    old="'console=ttyS0 rdinit=/init panic=3 loglevel=7'"
    assert src.count(old)==1
    new="('console=ttyS0 rdinit=/init panic=3 loglevel=5' if readonly and not cut else 'console=ttyS0 rdinit=/init panic=3 loglevel=7')"
    ns=dict(vars(base));exec(compile(src.replace(old,new),inspect.getsourcefile(base.runvm),'exec'),ns)
    base.runvm=ns['runvm']
