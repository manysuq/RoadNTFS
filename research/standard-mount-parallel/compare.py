#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same module serial vs mount-only parallel admission, exact prior checked DATA."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-wide-data-window'/'compare.py'
raw=outer.read_bytes();assert hashlib.sha256(raw).hexdigest()=='6e893555daf5c5fe20204e981a4c796b76e3a63cc813f4f7d8577b0e7ca2a8c1'
extra=r"""
sub("choices=['base','large4','large16','wide4','wide16'],nargs='+',default=['base','large4','large16','wide4','wide16']",
    "choices=['wide16','wide16m'],nargs='+',default=['wide16','wide16m']")
sub('access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"',
    'access("/wide16m",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_mount_parallel=1":access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"')
sub("if mode in ('large4','large16','wide4','wide16'):", "if mode in ('large4','large16','wide4','wide16','wide16m'):")
assert t.count("if mode in ('base','large4','large16','wide4','wide16'):")==2
t=t.replace("if mode in ('base','large4','large16','wide4','wide16'):","if mode in ('base','large4','large16','wide4','wide16','wide16m'):")
assert t.count("mode[4:] if mode.startswith('wide')else mode[5:]")==2
t=t.replace("mode[4:] if mode.startswith('wide')else mode[5:]","mode[4:].rstrip('m') if mode.startswith('wide')else mode[5:]")
assert t.count('"STANDARD_WIDE_WINDOW "};')==2
t=t.replace('"STANDARD_WIDE_WINDOW "};','"STANDARD_WIDE_WINDOW ","STANDARD_MOUNT_PARALLEL "};')
sub('for(unsigned i=0;i<12;i++)','for(unsigned i=0;i<13;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<9;i++)')
sub("row['wide']=c",'''row['wide']=c
                                        if mode=='wide16m':
                                            mp=fields(log,'STANDARD_MOUNT_PARALLEL')
                                            assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['fallback']==mp['rc']==mp['log_rc']==mp['primary_rc']==mp['observed_error']==0 and mp['log_pages']==512 and mp['log_batches']==16,mp
                                            assert mp['total_ns']>=mp['worker_ns'] and mp['total_ns']>=mp['primary_ns'] and mp['overlap_ns']<=min(mp['worker_ns'],mp['primary_ns']) and mp['total_ns']<=row['mount_ns'],mp
                                            row['mount_parallel']=mp
                                        else:assert 'STANDARD_MOUNT_PARALLEL 'not in log''')
sub("row['reopen_wide']=c",'''row['reopen_wide']=c
                                        if mode=='wide16m':
                                            mp=fields(reopen_log,'REOPEN_SESSION STANDARD_MOUNT_PARALLEL')
                                            assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['fallback']==mp['rc']==mp['log_rc']==mp['primary_rc']==mp['observed_error']==0 and mp['log_pages']==512 and mp['log_batches']==16,mp
                                            row['reopen_mount_parallel']=mp
                                        else:assert 'REOPEN_SESSION STANDARD_MOUNT_PARALLEL 'not in reopen_log''')
sub("'WIDE_DATA_ROW '","'MOUNT_PARALLEL_COMPARE_ROW '")
sub("'WIDE_DATA_PASS rows='","'MOUNT_PARALLEL_COMPARE_PASS rows='")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
