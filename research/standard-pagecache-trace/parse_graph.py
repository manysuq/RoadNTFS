#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Parse fully retained function graph returns; inclusive times overlap."""
import re
from decimal import Decimal
def parse_graph(log):
    filters=re.findall(r'^GRAPH_FILTERS ([^\r\n]+)',log,re.M);assert len(filters)==1
    names=filters[0].split();assert len(names)==len(set(names))and '__filemap_get_folio_mpol'in names
    stats=re.findall(r'^GRAPH_CPU_STATS (\d+) BEGIN\r?\n(.*?)^GRAPH_CPU_STATS END\r?$',log,re.M|re.S)
    traces=re.findall(r'^GRAPH_RAW_BEGIN\r?\n(.*?)^GRAPH_RAW_END\r?$',log,re.M|re.S);assert len(traces)==1
    trace=traces[0]
    # Preserve the raw trace even if it is unsupported/incomplete; it is
    # never counted as a qualified row until every check below and raw oracle.
    print('GRAPH_RETAINED_BEGIN',flush=True)
    for i,s in stats:print(f'GRAPH_CPU_STATS {i} BEGIN\n'+s+'GRAPH_CPU_STATS END',flush=True)
    print('GRAPH_FILTERS '+' '.join(names),flush=True);print('GRAPH_RAW_BEGIN\n'+trace+'GRAPH_RAW_END',flush=True)
    print('GRAPH_RETAINED_END',flush=True)
    assert [int(i)for i,_ in stats]==[0,1],stats
    entries=0
    for _,s in stats:
        for key in ('overrun','commit overrun','dropped events'):
            m=re.findall(r'^\s*'+key+r':\s*(\d+)',s,re.M);assert m==['0'],(key,s)
        m=re.findall(r'^\s*entries:\s*(\d+)',s,re.M);assert len(m)==1,s;entries+=int(m[0])
    assert entries>0,stats
    # Function-graph tracer can omit the generic latency-format header.
    # Require exact kernel ring entry count and no drops in either format.
    m=re.findall(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)',trace)
    if m:assert len(m)==1 and int(m[0][0])==int(m[0][1])==entries,m
    out={n:dict(calls=0,inclusive_ns=0)for n in names};starts=dict.fromkeys(names,0)
    for l in trace.splitlines():
        # funcgraph-tail marks non-leaf return with function name; leaf
        # records combine paired entry/return. Ignore separators.
        if '|'not in l:continue
        left,right=l.rsplit('|',1)
        dur=re.search(r'(\d+\.\d+)\s+us',left)
        if not dur:
            m=re.search(r'^\s*([\w.$]+)\(\)\s*\{',right)
            if m:
                n=m.group(1);assert n in starts,(n,names);starts[n]+=1
            continue
        name=re.search(r'(?:\}\s*/\*\s*([\w.$]+)(?:\(\))?\s*\*/|([\w.$]+)\(\);)',right)
        assert name,(left,right)
        n=name.group(1)or name.group(2)
        assert n in out,(n,names)
        if name.group(2):starts[n]+=1
        out[n]['calls']+=1;out[n]['inclusive_ns']+=int(Decimal(dur.group(1))*1000)
    assert all(starts[n]==out[n]['calls']for n in names),(starts,out)
    assert 2*sum(starts.values())==entries,(entries,starts,out)
    assert out['__filemap_get_folio_mpol']['calls']>0,out
    return dict(filters=names,entries=entries,inclusive=out,ring_overrun=0)
