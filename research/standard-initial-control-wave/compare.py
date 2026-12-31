#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same module scalar vs exact initial-control wave, serial mount otherwise identical."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-wide-data-window'/'compare.py'
raw=outer.read_bytes();assert hashlib.sha256(raw).hexdigest()=='6e893555daf5c5fe20204e981a4c796b76e3a63cc813f4f7d8577b0e7ca2a8c1'
extra=r"""
sub("choices=['base','large4','large16','wide4','wide16'],nargs='+',default=['base','large4','large16','wide4','wide16']",
    "choices=['wide16','wide16c'],nargs='+',default=['wide16','wide16c']")
sub('access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"',
    'access("/wide16c",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_initial_control_wave=1":access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"')
sub("if mode in ('large4','large16','wide4','wide16'):", "if mode in ('large4','large16','wide4','wide16','wide16c'):")
assert t.count("if mode in ('base','large4','large16','wide4','wide16'):")==2
t=t.replace("if mode in ('base','large4','large16','wide4','wide16'):","if mode in ('base','large4','large16','wide4','wide16','wide16c'):")
assert t.count("mode[4:] if mode.startswith('wide')else mode[5:]")==2
t=t.replace("mode[4:] if mode.startswith('wide')else mode[5:]","mode[4:].rstrip('c') if mode.startswith('wide')else mode[5:]")
assert t.count('"STANDARD_WIDE_WINDOW "};')==2
t=t.replace('"STANDARD_WIDE_WINDOW "};','"STANDARD_WIDE_WINDOW ","MOUNT_INITIAL_CONTROL "};')
sub('for(unsigned i=0;i<12;i++)','for(unsigned i=0;i<13;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<9;i++)')
sub("row['wide']=c",'''row['wide']=c
                                        if mode=='wide16c':
                                            mp=fields(log,'MOUNT_INITIAL_CONTROL')
                                            assert mp==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),mp
                                            row['initial_control']=mp
                                        else:assert 'MOUNT_INITIAL_CONTROL 'not in log''')
sub("row['reopen_wide']=c",'''row['reopen_wide']=c
                                        if mode=='wide16c':
                                            mp=fields(reopen_log,'REOPEN_SESSION MOUNT_INITIAL_CONTROL')
                                            assert mp==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),mp
                                            row['reopen_initial_control']=mp
                                        else:assert 'REOPEN_SESSION MOUNT_INITIAL_CONTROL 'not in reopen_log''')
sub("'WIDE_DATA_ROW '","'INITIAL_CONTROL_COMPARE_ROW '")
sub("'WIDE_DATA_PASS rows='","'INITIAL_CONTROL_COMPARE_PASS rows='")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
