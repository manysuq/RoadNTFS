#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same diagnostic, independently exact clean-cache prefill before write."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-large-warm-cache'/'compare.py';raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='d3a21753321dec631ff619e58aec703072cf82051d106db9b8dba70251ab1426'
extra=r"""
sub('access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"',
    'access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_parallel_single_read=1 standard_large_write_phase=1"')
assert t.count('"STANDARD_WIDE_WINDOW "};')==2
t=t.replace('"STANDARD_WIDE_WINDOW "};','"STANDARD_WIDE_WINDOW ","STANDARD_PARALLEL_READ ","STANDARD_LARGE_WRITE_PHASE "};')
sub('for(unsigned i=0;i<12;i++)','for(unsigned i=0;i<14;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<10;i++)')
sub("row['wide']=c",'''row['wide']=c
                                        if mode=='wide16':
                                            pr=fields(log,'STANDARD_PARALLEL_READ');assert not any(pr[k]for k in ('leases','released','submits','completed','inflight','active','peak')) and pr['admit_entries']==128 and pr['publish_entries']==calls and pr['close_entries']==1,pr
                                            row['parallel']=pr
                                            lp=fields(log,'STANDARD_LARGE_WRITE_PHASE')
                                            assert lp['admit']==lp['generic']==128 and lp['accepted']==lp['end_accepted']==16777216,lp
                                            assert lp['admit_fail']==lp['begin_fail']==lp['end_fail']==lp['short']==lp['bfill']==lp['marker']==lp['full']==0,lp
                                            assert lp['begin']==lp['grab']==lp['wait']==lp['end']==lp['dirty']==lp['cached']==q['begins'] and lp['dirty_pages']==4096,lp
                                            assert lp['generic_ns']>=lp['begin_ns']+lp['end_ns'] and lp['begin_ns']>=lp['grab_ns']+lp['wait_ns']+lp['bfill_ns'],lp
                                            assert lp['end_ns']>=lp['full_ns']+lp['short_ns']+lp['bits_ns']+lp['mark_ns']+lp['release_ns'],lp
                                            row['write_phase']=lp''')
sub("row['reopen_wide']=c",'''row['reopen_wide']=c
                                        if mode=='wide16':
                                            pr=fields(reopen_log,'REOPEN_SESSION STANDARD_PARALLEL_READ');assert not any(pr[k]for k in ('leases','released','submits','completed','inflight','active','peak','admit_entries','publish_entries')) and pr['close_entries']==1,pr
                                            row['reopen_parallel']=pr
                                            lp=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_WRITE_PHASE');assert not any(lp.values()),lp
                                            row['reopen_write_phase']=lp''')
sub("'WARM_CACHE_ROW '","'LARGE_PHASE_WARM_ROW '")
sub("'WARM_CACHE_PASS rows='","'LARGE_PHASE_WARM_PASS rows='")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
