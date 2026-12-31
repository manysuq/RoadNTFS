#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exact retained sampled guest graph; selected-child-exclusive attribution."""
import re
from decimal import Decimal
def parse_graph(log):
 roots=re.findall(r'^GRAPH_ROOTS ([^\r\n]+)',log,re.M);filters=re.findall(r'^GRAPH_FILTERS ([^\r\n]+)',log,re.M);assert len(roots)==len(filters)==1
 unavailable=re.findall(r'^GRAPH_UNAVAILABLE([^\r\n]*)',log,re.M);assert len(unavailable)==1;unavailable=unavailable[0].split()
 roots=roots[0].split();names=filters[0].split();assert not set(names)&set(unavailable) and len(unavailable)==len(set(unavailable));assert len(names)==len(set(names))and len(roots)==len(set(roots))and set(roots)<=set(names)and 'generic_perform_write'in roots
 stats=re.findall(r'^GRAPH_CPU_STATS (\d+) BEGIN\r?\n(.*?)^GRAPH_CPU_STATS END\r?$',log,re.M|re.S);traces=re.findall(r'^GRAPH_RAW_BEGIN\r?\n(.*?)^GRAPH_RAW_END\r?$',log,re.M|re.S);assert len(traces)==1;trace=traces[0]
 print('GRAPH_RETAINED_BEGIN',flush=True)
 for i,s in stats:print(f'GRAPH_CPU_STATS {i} BEGIN\n'+s+'GRAPH_CPU_STATS END',flush=True)
 print('GRAPH_ROOTS '+' '.join(roots));print('GRAPH_FILTERS '+' '.join(names));print('GRAPH_UNAVAILABLE '+' '.join(unavailable));print('GRAPH_RAW_BEGIN\n'+trace+'GRAPH_RAW_END',flush=True);print('GRAPH_RETAINED_END',flush=True)
 assert [int(i)for i,_ in stats]==[0,1];entries=0
 for _,s in stats:
  for key in ('overrun','commit overrun','dropped events'):assert re.findall(r'^\s*'+key+r':\s*(\d+)',s,re.M)==['0'],(key,s)
  m=re.findall(r'^\s*entries:\s*(\d+)',s,re.M);assert len(m)==1;entries+=int(m[0])
 assert entries>0;m=re.findall(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)',trace)
 if m:assert len(m)==1 and int(m[0][0])==int(m[0][1])==entries,m
 out={n:dict(calls=0,inclusive_ns=0,exclusive_selected_ns=0)for n in names};starts=dict.fromkeys(names,0);stack=[];top=0;tree={}
 def finish(n,d,t):
  nonlocal top
  assert n in out and d>=t>=0,(n,d,t)
  out[n]['calls']+=1;out[n]['inclusive_ns']+=d;out[n]['exclusive_selected_ns']+=d-t
  if stack:
   par=stack[-1];par[1]+=d;key=par[0]+' -> '+n;z=tree.setdefault(key,dict(calls=0,inclusive_ns=0));z['calls']+=1;z['inclusive_ns']+=d
  else:assert n in roots,n;top+=1
 for l in trace.splitlines():
  if '|'not in l:continue
  left,right=l.rsplit('|',1);dur=re.search(r'(\d+\.\d+)\s+us',left)
  if not dur:
   m=re.search(r'^\s*([\w.$]+)(?: \[(rust_ntfs|ntfs3)\])?\(\)\s*\{',right)
   if m:
    n=m.group(1);mod=m.group(2);assert n in starts and (not n.startswith('slf_')or mod=='rust_ntfs');starts[n]+=1;stack.append([n,0])
   continue
  m=re.search(r'(?:\}\s*/\*\s*([\w.$]+)(?: \[(rust_ntfs|ntfs3)\])?(?:\(\))?\s*\*/|([\w.$]+)(?: \[(rust_ntfs|ntfs3)\])?\(\);)',right);assert m,(left,right);n=m.group(1)or m.group(3);mod=m.group(2)or m.group(4);assert not n.startswith('slf_')or mod=='rust_ntfs';ns=int(Decimal(dur.group(1))*1000)
  if m.group(3):starts[n]+=1;finish(n,ns,0)
  else:
   assert stack and stack[-1][0]==n,(n,stack);fr=stack.pop();finish(n,ns,fr[1])
 assert not stack and all(starts[n]==out[n]['calls']for n in names),(stack,starts,out)
 assert 2*sum(starts.values())==entries and top==32,(entries,starts,top)
 # Exclusive means only selected descendants subtracted: it includes
 # untraced functions and instrumentation and is NOT exact kernel CPU.
 return dict(filters=names,unavailable=unavailable,roots=roots,top_calls=top,entries=entries,inclusive=out,edges=tree,ring_overrun=0)
