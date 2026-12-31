#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exact cold/short/partial/warm owner chunks, read-cache fallback and admission."""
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
csub('#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1"','#define OPT FAST " standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_direct_owner_chunks=1"')
csub('nogroupbase=flag("/nogroupbase"),','chunkwithoutlarge=flag("/chunkwithoutlarge"),chunkwithoutdirect=flag("/chunkwithoutdirect"),nogroupbase=flag("/nogroupbase"),')
csub('const char *opts=nogroupbase?', 'const char *opts=chunkwithoutlarge?FAST " standard_direct_owner_chunks=1":chunkwithoutdirect?BASE " standard_normal_contract_fast=1 standard_cold_wave=1 standard_large_folio_pages=16 standard_direct_owner_chunks=1":nogroupbase?')
csub('if(nogroupbase||bad||nofast||nodirect||wave||admission){','if(chunkwithoutlarge||chunkwithoutdirect||nogroupbase||bad||nofast||nodirect||wave||admission){')
csub('"STANDARD_LARGE_READ_WAVE "};','"STANDARD_LARGE_READ_WAVE ","STANDARD_DIRECT_CHUNKS "};')
sub("modes=['nogroupbase'","modes=['chunkwithoutlarge','chunkwithoutdirect','nogroupbase'")
sub("if mode in ('nogroupbase','bad','nofast','nodirect','badwave','admission'):",
    "if mode in ('chunkwithoutlarge','chunkwithoutdirect','nogroupbase','bad','nofast','nodirect','badwave','admission'):")
sub("row['grouped']=g","row['grouped']=g;ch=fields(log,'STANDARD_DIRECT_CHUNKS');assert not any(ch.values()),ch;row['chunks']=ch")
sub("and 'STANDARD_LARGE_READ_WAVE ' not in log","and 'STANDARD_LARGE_READ_WAVE ' not in log and 'STANDARD_DIRECT_CHUNKS ' not in log")
sub("            row.update(grouped=g,exact_image=True,",
    """            ch=fields(log,'STANDARD_DIRECT_CHUNKS')
            assert ch['attempts']==ds['attempts'] and ch['fallback']==0 and ch['selected']==ds['selected'] and ch['pages']==ds['pages'] and 0<=ch['actual']<=ch['adds']<=ch['pages'],ch
            assert ch['adds']=={'short':1,'fault':0,'small':1,'warm':4,'partial':4,'raw-open':1,'raw-cache':1}[mode],ch
            cr=fields(rl,'STANDARD_DIRECT_CHUNKS');assert not any(cr.values()),cr
            row.update(grouped=g,chunks=ch,exact_image=True,""")
sub("'LARGE_GROUP_QUAL_ROW '","'LARGE_CHUNK_QUAL_ROW '")
sub("'LARGE_GROUP_QUAL_PASS'","'LARGE_CHUNK_QUAL_PASS'")
'''
exec(compile(t.replace(anchor,extra+"\n"+anchor),str(p),'exec'),{'__file__':str(p),'__name__':__name__})
