#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Order-0 source-view refactor vs previous exact direct, matched full workload."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub('modules={mode:a.module for mode in a.mode}','modules={mode:(a.baseline if mode=="base" else a.module)for mode in a.mode}')
sub("p.add_argument('--module',type=Path,required=True)","p.add_argument('--baseline',type=Path,required=True);p.add_argument('--module',type=Path,required=True)")
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['base','view'],nargs='+',default=['base','view']")
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode in ('base','view'):entries.append(('direct',0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('base','view'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode in ('base','view'):")
sub("'DIRECT_DATA_ROW '","'SOURCE_VIEW_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'SOURCE_VIEW_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
