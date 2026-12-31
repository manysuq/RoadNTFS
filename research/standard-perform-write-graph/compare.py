#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Guest-only sampled generic buffered-write call graph, cold or exact prefill."""
import hashlib,sys
from pathlib import Path
H=Path(__file__).resolve().parent
warm='--prefill' in sys.argv
if warm:sys.argv.remove('--prefill')
outer=H.parent/('standard-large-warm-cache'if warm else'standard-wide-data-window')/'compare.py';raw=outer.read_bytes();assert hashlib.sha256(raw).hexdigest()==('d3a21753321dec631ff619e58aec703072cf82051d106db9b8dba70251ab1426'if warm else'6e893555daf5c5fe20204e981a4c796b76e3a63cc813f4f7d8577b0e7ca2a8c1')
g=(H/'trace_guest.h').read_text()
pw='uint64_t ca=cpu_ns(),a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns(),cbp=cpu_ns();pw[e]=b-a;pwc+=cbp-ca;'if warm else'uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;'
start_line='struct io pre=used();uint64_t start=ns(),cs=cpu_ns();last=start;'if warm else'struct io pre=used();uint64_t start=ns();last=start;'
end_line='uint64_t end=ns(),ce=cpu_ns();struct io z=used();'if warm else'uint64_t end=ns();struct io z=used();'
source_edits=[('int main(void){',g+'\nint main(void){'),(start_line,'graph_setup();'+start_line),(pw,'if(e%4==0){ctl("/trace/tracing_on","1\\n");}'+pw+'if(e%4==0){ctl("/trace/tracing_on","0\\n");}'),(end_line,end_line+'graph_dump();')]
# In the prefill wrapper, pwrite CPU instrumentation already applied just
# before guest compile; in cold wrapper it is still the original line.
anchor_source="        exe=sm.cc(z,'guest',prefix+'\\n'+source)"if warm else"        prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)"
guest_subs='\n'.join('        sub('+repr(a)+','+repr(b)+')' for a,b in source_edits)+'\n'+anchor_source
extra='sub('+repr(anchor_source)+','+repr(guest_subs)+')\n'
extra+=r"""
sub("sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B","sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B\nsys.path.insert(0,str(H.parent/'standard-perform-write-graph'))\nfrom parse_graph import parse_graph")
sub("                    io=fields(log,'MATCH_RESULT')","                    io=fields(log,'MATCH_RESULT');graph=parse_graph(log)")
"""
if warm:extra+=r"""
sub("pwrite_ns=[j[1]for j in measured],fsync_ns=fs,prefill=pf,phase_cpu=fields(log,'WARM_PHASE_CPU'),**io)","pwrite_ns=[j[1]for j in measured],fsync_ns=fs,prefill=pf,phase_cpu=fields(log,'WARM_PHASE_CPU'),graph=graph,**io)")
sub("'WARM_CACHE_ROW '","'PERFORM_GRAPH_WARM_ROW '")
sub("'WARM_CACHE_PASS rows='","'PERFORM_GRAPH_WARM_PASS rows='")
"""
else:extra+=r"""
sub("pwrite_ns=[j[1]for j in measured],fsync_ns=fs,**io)","pwrite_ns=[j[1]for j in measured],fsync_ns=fs,graph=graph,**io)")
sub("'WIDE_DATA_ROW '","'PERFORM_GRAPH_COLD_ROW '")
sub("'WIDE_DATA_PASS rows='","'PERFORM_GRAPH_COLD_PASS rows='")
"""
extra+=r"""
sub("row['large']=q","row['large']=q\n                                    assert graph['top_calls']==32 and graph['inclusive']['generic_perform_write']['calls']==32,graph\n                                    if 'slf_write_begin' in graph['inclusive']:assert 32<=graph['inclusive']['slf_write_begin']['calls']<=q['begins'],(graph,q)")
"""
text=raw.decode();anchor='\ntext=raw.decode()';assert text.count(anchor)==1
exec(compile(text.replace(anchor,'\nextra += '+repr(extra)+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
