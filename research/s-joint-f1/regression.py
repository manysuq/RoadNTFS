#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain the #54 wide and exact native EOF S-only path in the common format."""
from pathlib import Path
import joint as gate
import stamped_positive,tail_exact
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True)
    a=p.parse_args()
    opts='typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 borrow_folios=1 joint_policy=0'
    stamped_positive.run(gate,module=a.s_module,opts=opts)
    tail_exact.run(gate,module=a.s_module,opts=opts,wide=True,eof_refusal=True)
