#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented no-write phase diagnostic; no speed comparison."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-read-window'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='f3ae207cebe9822b64c77b23091ebdba1c0cf4dd7645f0011b75dd4950b20673'
edit=r'''
for win in (32,64,128):
    csub('standard_read_window_pages='+str(win)+'"', 'standard_read_window_pages='+str(win)+' standard_io_phase_profile=1"')
csub('"STANDARD_READ_WINDOW "};','"STANDARD_READ_WINDOW ","STANDARD_IO_SCALAR ","STANDARD_IO_READ_WAVE ","STANDARD_IO_WRITE "};')
sub("order=list(a.mode)+['ntfs3'];","order=['w128'];")
sub("row['wave']=wa", """row['wave']=wa
                    sc=fields(log,'STANDARD_IO_SCALAR');wv=fields(log,'STANDARD_IO_READ_WAVE');wr=fields(log,'STANDARD_IO_WRITE')
                    assert sc['active']==0 and not sc['bulk_fallback'] and not sc['fallback_ns'],sc
                    assert not any(wr.values()),wr
                    if workload=='seq':
                        assert not any(sc.values()) and wv['calls']==32 and wv['pages']==4096,(sc,wv)
                        assert all(wv[k]>0 for k in ('hold_ns','map_ns','build_ns','submit_wait_ns','check_mark_ns','cleanup_ns')),wv
                    else:
                        assert not any(wv.values()) and sc['calls']==sc['bulk_calls']==256 and sc['bytes']==sc['bulk_bytes']==1<<20,(sc,wv)
                        assert all(sc[k]>0 for k in ('total_ns','zero_ns','map_ns','cached_ns','bulk_ns','copy_ns')),sc
                    row.update(io_scalar=sc,io_wave=wv,io_write=wr)""")
sub("'READ_WINDOW_ROW '","'IO_PROFILE_READ_ROW '")
sub("'READ_WINDOW_PASS'","'IO_PROFILE_READ_PASS'")
'''
anchor="exec(compile(t,str(p),'exec'),globals())"
text=raw.decode()
assert text.count(anchor)==1
exec(compile(text.replace(anchor,edit+"\n"+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
