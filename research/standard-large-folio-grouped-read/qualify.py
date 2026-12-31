#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the same independent large-owner writer qualification with grouped reads enabled."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-folio'
p=P/'qualify.py'
raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9ac2d7b58f156e17649373be084467d206953344eaf567e534f84adc4d2c4c61'
t=raw.decode()
c=(P/'qual_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='ce6b32eec4b5d4e9494f02aa3e101a1fc25371ae4548236acd1676f21ec43f73'
src=c.decode()
def csub(a,b):
    global src
    assert src.count(a)==1,(a,src.count(a));src=src.replace(a,b)
def sub(a,b):
    global t
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
csub('#define OPT FAST " standard_large_folio_pages=16"','#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1"')
csub('bad=flag("/bad"),','nogroupbase=flag("/nogroupbase"),bad=flag("/bad"),')
csub('const char *opts=bad?FAST " standard_large_folio_pages=2":',
     'const char *opts=nogroupbase?FAST " standard_large_grouped_read=1":bad?FAST " standard_large_folio_pages=2 standard_large_grouped_read=1":')
csub('standard_cold_wave=1 standard_large_folio_pages=16":','standard_cold_wave=1 standard_large_folio_pages=16 standard_large_grouped_read=1":')
csub('if(bad||nofast||nodirect||wave||admission){','if(nogroupbase||bad||nofast||nodirect||wave||admission){')
csub('"STANDARD_LARGE_FOLIO "};','"STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE "};')
sub("modes=['bad'", "modes=['nogroupbase','bad'")
sub("(H/'qual_guest.c').read_text()","src")
sub("if mode in ('bad','nofast','nodirect','badwave','admission'):",
    "if mode in ('nogroupbase','bad','nofast','nodirect','badwave','admission'):")
sub("row['large']=q",
    "row['large']=q;g=fields(log,'STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g;row['grouped']=g")
sub("else:assert 'STANDARD_LARGE_FOLIO ' not in log",
    "else:assert 'STANDARD_LARGE_FOLIO ' not in log and 'STANDARD_LARGE_READ_WAVE ' not in log")
sub("            row.update(exact_image=True,",
    """            g=fields(log,'STANDARD_LARGE_READ_WAVE')
            assert g['waves']==g['drained'] and g['max']<=128 and g['pages']<=ss['fill_reads'] and not any(g[k]for k in ('fail','failed_waves','failed_pages','failed_owners','failed_bios')),g
            gr=fields(rl,'STANDARD_LARGE_READ_WAVE');assert not any(gr.values()),gr
            row.update(grouped=g,exact_image=True,""")
sub("'LARGE_FOLIO_QUAL_ROW '","'LARGE_GROUP_QUAL_ROW '")
sub("'LARGE_FOLIO_QUAL_PASS'","'LARGE_GROUP_QUAL_PASS'")
exec(compile(t,str(p),'exec'),globals())
