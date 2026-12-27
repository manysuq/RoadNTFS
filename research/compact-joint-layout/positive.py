#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Shared ordinary application & independent complete native+control oracle."""
import layout,normal
import sys
if __name__=='__main__':
    if '--fixed-only' in sys.argv:
        b=layout.B;normal.EVENT=[('F',17*b,2*b),('F',17*b+b-7,18),('F',3000*b,1),('F',3000*b+11,137),
          ('F',2999*b+17,99),('F',3000*b+99,3),('F',17*b,2*b),('F',4096*b-1,1)]
    normal.normal('--shared' not in sys.argv,layout_fmt=layout)
