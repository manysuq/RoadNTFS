#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same module wide16 vs wide16+only shared-read gate, unchanged checked write oracle."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-wide-data-window'/'compare.py'
raw=outer.read_bytes();assert hashlib.sha256(raw).hexdigest()=='6e893555daf5c5fe20204e981a4c796b76e3a63cc813f4f7d8577b0e7ca2a8c1'
extra=r"""
sub("choices=['base','large4','large16','wide4','wide16'],nargs='+',default=['base','large4','large16','wide4','wide16']",
    "choices=['wide16','wide16p'],nargs='+',default=['wide16','wide16p']")
sub('access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"',
    'access("/wide16p",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_parallel_single_read=1":access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"')
sub("if mode in ('large4','large16','wide4','wide16'):", "if mode in ('large4','large16','wide4','wide16','wide16p'):")
assert t.count("if mode in ('base','large4','large16','wide4','wide16'):")==2
t=t.replace("if mode in ('base','large4','large16','wide4','wide16'):","if mode in ('base','large4','large16','wide4','wide16','wide16p'):")
assert t.count("mode[4:] if mode.startswith('wide')else mode[5:]")==2
t=t.replace("mode[4:] if mode.startswith('wide')else mode[5:]","mode[4:].rstrip('p') if mode.startswith('wide')else mode[5:]")
assert t.count('"STANDARD_WIDE_WINDOW "};')==2
t=t.replace('"STANDARD_WIDE_WINDOW "};','"STANDARD_WIDE_WINDOW ","STANDARD_PARALLEL_READ "};')
sub('for(unsigned i=0;i<12;i++)','for(unsigned i=0;i<13;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<9;i++)')
sub("row['wide']=c",'''row['wide']=c
                                        if mode=='wide16p':
                                            pr=fields(log,'STANDARD_PARALLEL_READ')
                                            assert not any(pr[k]for k in ('leases','released','submits','completed','inflight','active','peak')),pr
                                            assert pr['admit_entries']==128 and pr['publish_entries']==calls and pr['close_entries']==1 and pr['writer_checks']==sum(pr[k+'_entries']for k in ('admit','publish','fsync','close')),pr
                                            row['parallel']=pr
                                        else:assert 'STANDARD_PARALLEL_READ 'not in log''')
sub("row['reopen_wide']=c",'''row['reopen_wide']=c
                                        if mode=='wide16p':
                                            pr=fields(reopen_log,'REOPEN_SESSION STANDARD_PARALLEL_READ')
                                            assert not any(pr[k]for k in ('leases','released','submits','completed','inflight','active','peak','admit_entries','publish_entries')),pr
                                            assert pr['close_entries']==1,pr;row['reopen_parallel']=pr
                                        else:assert 'REOPEN_SESSION STANDARD_PARALLEL_READ 'not in reopen_log''')
sub("'WIDE_DATA_ROW '","'PARALLEL_WRITE_ROW '")
sub("'WIDE_DATA_PASS rows='","'PARALLEL_WRITE_PASS rows='")
"""
text=raw.decode()
anchor='\ntext=raw.decode()'
assert text.count(anchor)==1
# Extend the existing nested exact source transformation, no rewrite of its
# original oracle, native stock or paired fresh-fixture logic.
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
