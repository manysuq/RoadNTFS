#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented cold 16MiB writer diagnostic; no speed claim."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-parallel-read'/'write_compare.py';raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='05097590a5e3a12811ef387b3d1376f92846b83fdd185c0438c177a4a90da105'
extra=r"""
sub('standard_parallel_single_read=1":access("/wide16"', 'standard_parallel_single_read=1 standard_large_write_phase=1":access("/wide16"')
assert t.count('"STANDARD_PARALLEL_READ "};')==2
t=t.replace('"STANDARD_PARALLEL_READ "};','"STANDARD_PARALLEL_READ ","STANDARD_LARGE_WRITE_PHASE "};')
sub('for(unsigned i=0;i<13;i++)','for(unsigned i=0;i<14;i++)')
sub('for(unsigned i=0;i<9;i++)','for(unsigned i=0;i<10;i++)')
sub("row['parallel']=pr",'''row['parallel']=pr
                                            lp=fields(log,'STANDARD_LARGE_WRITE_PHASE')
                                            assert lp['admit']==lp['generic']==128 and lp['accepted']==lp['end_accepted']==16777216,lp
                                            assert lp['admit_fail']==lp['begin_fail']==lp['end_fail']==lp['short']==lp['bfill']==0,lp
                                            assert lp['begin']==lp['grab']==lp['wait']==lp['end']==lp['dirty']==q['begins'] and lp['dirty_pages']==4096,lp
                                            assert lp['marker']==lp['full']==lp['begin'] and lp['cached']==0,lp
                                            assert lp['generic_ns']>=lp['begin_ns']+lp['end_ns'] and lp['begin_ns']>=lp['grab_ns']+lp['wait_ns']+lp['bfill_ns'],lp
                                            assert lp['end_ns']>=lp['full_ns']+lp['short_ns']+lp['bits_ns']+lp['mark_ns']+lp['release_ns'],lp
                                            row['write_phase']=lp''')
sub("row['reopen_parallel']=pr",'''row['reopen_parallel']=pr
                                            lp=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_WRITE_PHASE');assert not any(lp.values()),lp
                                            row['reopen_write_phase']=lp''')
sub("'PARALLEL_WRITE_ROW '","'LARGE_PHASE_COLD_ROW '")
sub("'PARALLEL_WRITE_PASS rows='","'LARGE_PHASE_COLD_PASS rows='")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
