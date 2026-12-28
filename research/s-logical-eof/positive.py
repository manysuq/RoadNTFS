#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same binary on both exact-EOF geometries, both source modes, wide partial."""
from pathlib import Path
import sys
import unified as gate
# unified.py has already put the historical fixture adapters on sys.path
import stamped_positive
import tail_exact
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True)
    p.add_argument('--staged',action='store_true');p.add_argument('--borrowed',action='store_true')
    a=p.parse_args();assert a.staged!=a.borrowed
    opts='typed_delay_ms=60000 s_window_pages=2048'
    if a.borrowed:opts+=' extent_submit=1 borrow_folios=1'
    stamped_positive.run(gate,module=a.s_module,opts=opts)
    tail_exact.run(gate,module=a.s_module,opts=opts,wide=a.borrowed,eof_refusal=True)
