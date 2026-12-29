#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Small trace time intervals for proof context, not benchmark latency."""
import argparse,json,re
from pathlib import Path

def summarize(rows):
    out=[]
    for r in rows:
        assert r['status']=='verified' and r['native_readonly'] and r['budget_trace']
        trace=r['budget_trace'];epochs=trace['epochs'];segs=[];cur=None
        # Must use the same event indexing as the independent sector classifier.
        for line in trace['trace'].splitlines():
            mark=re.search(r'WAVE_EPOCH_(BEGIN|ACK|DRAIN)=(\d+)',line)
            if mark:
                if mark[1]=='ACK':cur=None
                else:cur=[];segs.append(cur)
                continue
            if cur is not None and ('block_rq_issue:' in line or 'block_rq_complete:' in line):
                t=re.search(r'\b(\d+)\.(\d{6}): block_rq_',line);assert t,line
                cur.append(int(t[1])*10**6+int(t[2]))
        assert len(segs)==len(epochs)
        summaries=[]
        for e,times in zip(epochs,segs):
            roles=e['roles']
            def event(role,kind):return [times[x['event']] for x in roles[role][kind]]
            def meta(kind):return event('file',kind)+event('indx',kind)
            def begin_end(roleset):
                i=[v for role in roleset for v in event(role,'issue')];c=[v for role in roleset for v in event(role,'complete')]
                return (min(i),max(c)) if i and c else None
            g=begin_end(('primary','mirror'));d=begin_end(('data',));m=begin_end(('file','indx'))
            f_i=event('flush','issue');f_c=event('flush','complete')
            n={'epoch':e['epoch'],'drain':e['drain'],'total_write_sectors':e['total_write_sectors']['issue'],
              'file_writes':sum(x['sectors'] for x in roles['file']['issue']),
              'indx_writes':sum(x['sectors'] for x in roles['indx']['issue']),
              'guard_writes':sum(x['sectors'] for k in ('primary','mirror') for x in roles[k]['issue']),
              'flushes':len(f_i),'data_window_us':None if d is None else d[1]-d[0],
              'metadata_window_us':None if m is None else m[1]-m[0],
              'guard_window_us':None if g is None else g[1]-g[0],
              'data_to_meta_us':None if m is None or d is None else m[0]-d[1],
              'last_meta_to_last_flush_us':None if m is None or not f_i else f_i[-1]-m[1],
              'first_to_last_request_us':max(times)-min(times) if times else None,
              'metadata_overlaps':bool(len(meta('issue'))>=2 and len(meta('complete'))>=2 and event('file','issue') and event('indx','issue') and max(min(event('file','issue')),min(event('indx','issue')))<min(meta('complete'))),
              'flush_service_us':[c-i for i,c in zip(f_i,f_c)]}
            assert all(x>=0 for x in n['flush_service_us'])
            summaries.append(n)
        out.append(dict(case=r['case'],mode=r['mode'],step=trace['step'],events=trace['trace_count'],epochs=summaries))
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trace',type=Path);args=p.parse_args();print(json.dumps(summarize(json.loads(args.trace.read_text())),indent=2))
