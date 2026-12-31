#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat exact large-owner regressions with separate wide fixed-DATA window."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
p=H.parent/'standard-large-folio-grouped-read'/'qualify.py'
raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='089f197129b5388bfe7f69cb9c749006ff5af12fb96da79c155906eaa17ed0e2'
t=raw.decode()
anchor="exec(compile(t,str(p),'exec'),globals())"
assert t.count(anchor)==1
extra=r'''
sub("sm,rg,nt,B=c.sm,c.rg,c.nt,c.B","sm,rg,nt,B=c.sm,c.rg,c.nt,c.B\nsys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)")
csub('#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1"','#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"')
csub('nogroupbase=flag("/nogroupbase"),','widewithoutlarge=flag("/widewithoutlarge"),widebadwindow=flag("/widebadwindow"),badsingle=flag("/badsingle"),singlewithoutgroup=flag("/singlewithoutgroup"),nogroupbase=flag("/nogroupbase"),')
csub('const char *opts=nogroupbase?', 'const char *opts=widewithoutlarge?FAST " standard_fixed_data_wide=1":widebadwindow?"standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=1024 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_fixed_data_wide=1":badsingle?FAST " standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=3":singlewithoutgroup?FAST " standard_large_folio_pages=16 standard_large_single_read=1":nogroupbase?')
csub('if(nogroupbase||bad||nofast||nodirect||wave||admission){','if(widewithoutlarge||widebadwindow||badsingle||singlewithoutgroup||nogroupbase||bad||nofast||nodirect||wave||admission){')
csub('"STANDARD_LARGE_READ_WAVE "};','"STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ ","STANDARD_WIDE_WINDOW "};')
sub("modes=['nogroupbase'","modes=['widewithoutlarge','widebadwindow','badsingle','singlewithoutgroup','nogroupbase'")
sub("if mode in ('nogroupbase','bad','nofast','nodirect','badwave','admission'):",
    "if mode in ('widewithoutlarge','widebadwindow','badsingle','singlewithoutgroup','nogroupbase','bad','nofast','nodirect','badwave','admission'):")
sub("row['grouped']=g","row['grouped']=g;one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one;row['single']=one;wide=fields(log,'STANDARD_WIDE_WINDOW');assert wide==dict(capacity=4096,extent=4096,gate=4096,max=0),wide;row['wide']=wide")
sub("and 'STANDARD_LARGE_READ_WAVE ' not in log","and 'STANDARD_LARGE_READ_WAVE ' not in log and 'STANDARD_LARGE_SINGLE_READ ' not in log and 'STANDARD_WIDE_WINDOW ' not in log")
sub("            row.update(grouped=g,exact_image=True,",
    """            one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and one['fail']==one['fallback']==0 and one['requested']==one['direct'],one
            one_reopen=fields(rl,'STANDARD_LARGE_SINGLE_READ');assert one_reopen['mode']==2 and not any(v for k,v in one_reopen.items()if k!='mode'),one_reopen
            wide=fields(log,'STANDARD_WIDE_WINDOW');assert wide==dict(capacity=4096,extent=4096,gate=4096,max={'short':3,'fault':0,'small':1,'warm':32,'partial':32,'raw-open':16,'raw-cache':16}[mode]),wide
            wr=fields(rl,'STANDARD_WIDE_WINDOW');assert wr==dict(capacity=4096,extent=4096,gate=4096,max=0),wr
            row.update(grouped=g,single=one,wide=wide,exact_image=True,""")
sub("'LARGE_GROUP_QUAL_ROW '","'WIDE_DATA_QUAL_ROW '")
sub("'LARGE_GROUP_QUAL_PASS'","'WIDE_DATA_QUAL_PASS'")
'''
exec(compile(t.replace(anchor,extra+"\n"+anchor),str(p),'exec'),{'__file__':str(p),'__name__':__name__})
