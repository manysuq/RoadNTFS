#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat original exact large-owner writer qualification with single direct read mode."""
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
csub('#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1"','#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2"')
csub('nogroupbase=flag("/nogroupbase"),','badsingle=flag("/badsingle"),singlewithoutgroup=flag("/singlewithoutgroup"),nogroupbase=flag("/nogroupbase"),')
csub('const char *opts=nogroupbase?', 'const char *opts=badsingle?FAST " standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=3":singlewithoutgroup?FAST " standard_large_folio_pages=16 standard_large_single_read=1":nogroupbase?')
csub('if(nogroupbase||bad||nofast||nodirect||wave||admission){','if(badsingle||singlewithoutgroup||nogroupbase||bad||nofast||nodirect||wave||admission){')
csub('"STANDARD_LARGE_READ_WAVE "};','"STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ "};')
sub("modes=['nogroupbase'","modes=['badsingle','singlewithoutgroup','nogroupbase'")
sub("if mode in ('nogroupbase','bad','nofast','nodirect','badwave','admission'):",
    "if mode in ('badsingle','singlewithoutgroup','nogroupbase','bad','nofast','nodirect','badwave','admission'):")
sub("row['grouped']=g","row['grouped']=g;one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one;row['single']=one")
sub("and 'STANDARD_LARGE_READ_WAVE ' not in log","and 'STANDARD_LARGE_READ_WAVE ' not in log and 'STANDARD_LARGE_SINGLE_READ ' not in log")
sub("            row.update(grouped=g,exact_image=True,",
    """            one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and one['fail']==one['fallback']==0 and one['requested']==one['direct'],one
            one_reopen=fields(rl,'STANDARD_LARGE_SINGLE_READ');assert one_reopen['mode']==2 and not any(v for k,v in one_reopen.items()if k!='mode'),one_reopen
            row.update(grouped=g,single=one,exact_image=True,""")
sub("'LARGE_GROUP_QUAL_ROW '","'LARGE_SINGLE_QUAL_ROW '")
sub("'LARGE_GROUP_QUAL_PASS'","'LARGE_SINGLE_QUAL_PASS'")
'''
exec(compile(t.replace(anchor,extra+"\n"+anchor),str(p),'exec'),{'__file__':str(p),'__name__':__name__})
