#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated kernel pagecache call-graph attribution, not speed comparison."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-parallel-read'/'write_compare.py';raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='05097590a5e3a12811ef387b3d1376f92846b83fdd185c0438c177a4a90da105'
g=(H/'trace_guest.h').read_text()
source_edits=[
 ('int main(void){',g+'\nint main(void){'),
 ('struct io pre=used();uint64_t start=ns();last=start;',
  'graph_setup();struct io pre=used();uint64_t start=ns();last=start;'),
 ('uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;',
  'ctl("/trace/tracing_on","1\\n");uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;ctl("/trace/tracing_on","0\\n");'),
 ('uint64_t end=ns();struct io z=used();','uint64_t end=ns();struct io z=used();graph_dump();')]
anchor_source="        prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)"
guest_subs='\n'.join('        sub('+repr(a)+','+repr(b)+')' for a,b in source_edits)+'\n'+anchor_source
extra='sub('+repr(anchor_source)+','+repr(guest_subs)+')\n'
extra+=r"""
sub("sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B","sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B\nsys.path.insert(0,str(H.parent/'standard-pagecache-trace'))\nfrom parse_graph import parse_graph")
sub("                    io=fields(log,'MATCH_RESULT')","                    io=fields(log,'MATCH_RESULT');graph=parse_graph(log)")
sub("pwrite_ns=[j[1]for j in measured],fsync_ns=fs,**io)","pwrite_ns=[j[1]for j in measured],fsync_ns=fs,graph=graph,**io)")
sub("row['large']=q","row['large']=q\n                                    assert graph['inclusive']['__filemap_get_folio_mpol']['calls']==q['begins'],(graph,q)")
sub("'PARALLEL_WRITE_ROW '","'PAGECACHE_GRAPH_ROW '")
sub("'PARALLEL_WRITE_PASS rows='","'PAGECACHE_GRAPH_PASS rows='")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
