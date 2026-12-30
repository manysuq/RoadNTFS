#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented fixed-data pwrite diagnostic; preserve all writer oracles."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub('standard_direct_folio=1"', 'standard_direct_folio=1 standard_io_phase_profile=1"')
sub("order=[*binaries,'ntfs3'];","order=['direct'];")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_IO_SCALAR ","STANDARD_IO_READ_WAVE ","STANDARD_IO_WRITE "};')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<7;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<11;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                sc=fields(log,'STANDARD_IO_SCALAR');wv=fields(log,'STANDARD_IO_READ_WAVE');wr=fields(log,'STANDARD_IO_WRITE')
                                assert not any(sc.values()) and not any(wv.values()),(sc,wv)
                                assert wr['calls']==128 and wr['requested_bytes']==wr['done_bytes']==16<<20,wr
                                assert wr['begin_calls']==wr['end_calls']==4096,wr
                                assert all(wr[k]>0 for k in ('admit_ns','typed_map_ns','gate_ns','generic_ns','begin_ns','grab_ns','end_ns','dirty_ns')),wr
                                row.update(io_scalar=sc,io_wave=wv,io_write=wr)''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                wr=fields(reopen_log,'REOPEN_SESSION STANDARD_IO_WRITE');assert not any(wr.values()),wr
                                row['reopen_io_write']=wr''')
sub("'DIRECT_DATA_ROW '","'IO_PROFILE_WRITE_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'IO_PROFILE_WRITE_PASS rows='")
"""
# Extend the inner derivation, not the independent byte oracles.
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""' )+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
