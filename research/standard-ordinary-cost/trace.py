# SPDX-License-Identifier: GPL-2.0-only
"""Independent physical-sector classification for matched proof-only trace."""
import re, struct

def analyze(w, seed, ids, log, calls, step, road):
    B,R,pr=w.B,w.R,w.pr
    clean=log.replace('\r','');t=re.findall(r'WAVE_BLOCK_TRACE_BEGIN\n(.*?)WAVE_BLOCK_TRACE_END',clean,re.S)
    assert len(t)==1;t=t[0]
    count=re.search(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)',t)
    assert count and count[1]==count[2], 'trace overflow'
    g=struct.unpack_from('<Q',seed,48)[0]*B;m=struct.unpack_from('<Q',seed,56)[0]*B
    mft,_,_=pr.stream(seed,pr.decode(seed[g:g+R]),0x80)
    record=pr.decode(mft[ids[0]*R:(ids[0]+1)*R]);runs,_,_=pr.mapping(record,0x80)
    _,state,up,lcns,shape=pr.wrapped_inputs(seed,ids);_,info=pr.one(*state,ids[0],up,pr.TIMES[0]);assert info['node']>=0
    def sectors(at): return set(range(at//512,at//512+8))
    def data(e):
        out=set()
        for vcn in range(w.position(e,True),w.position(e,True)+4):
            found=[l+vcn-v for v,l,n in runs if v<=vcn<v+n];assert len(found)==1
            out|=sectors(found[0]*B)
        return out
    meta={'file':sectors(shape['target_group_lcn']*B),'indx':sectors(lcns[info['node']]*B),
          'primary':sectors(g),'mirror':sectors(m)}
    rows=[];epoch=None;events=[];drain=False
    def push(n,events,drain):
        d=set() if drain else set().union(*(data(e) for e in range(n*step,(n+1)*step)))
        roles=dict(meta,data=d)
        wanted=set().union(*roles.values());assert sum(map(len,roles.values()))==len(wanted)
        summary={k:{'issue':[],'complete':[]} for k in (*roles,'flush','other')}
        writes={k:set() for k in ('issue','complete')};covered={k:0 for k in writes}
        for i,(ev,flags,at,nsec,line) in enumerate(events):
            if nsec and 'W' in flags:
                area=set(range(at,at+nsec));writes[ev]|=area;covered[ev]+=nsec
                for role,s in roles.items():
                    if area&s: summary[role][ev].append(dict(event=i,sectors=len(area&s)))
                if area-wanted:summary['other'][ev].append(dict(event=i,sectors=len(area-wanted)))
            elif nsec==0 and 'F' in flags:summary['flush'][ev].append(dict(event=i,sectors=0))
        def ix(role,k):return [e['event'] for e in summary[role][k]]
        def seq(*roles,k):return [i for role in roles for i in ix(role,k)]
        if not drain:
            assert all(d<=writes[k] for k in writes),'missing DATA coverage'
            assert all(summary['flush'][k] for k in writes),'missing flush'
        if road:
            guards=meta['primary']|meta['mirror'] if drain or n==0 else set()
            timestamp=set() if drain else meta['file']|meta['indx']
            exact=d|guards|timestamp
            for k in writes:
                assert writes[k]==exact and covered[k]==len(exact),(n,k,summary)
                assert len(summary['flush'][k])==(2 if n==0 and not drain else 1)
            if not drain:
                assert max(ix('data','complete'))<min(seq('file','indx',k='issue'))
                assert max(seq('file','indx',k='complete'))<ix('flush','issue')[-1]<ix('flush','complete')[-1]
                if n==0:assert max(seq('primary','mirror',k='complete'))<ix('flush','issue')[0]<ix('flush','complete')[0]<min(ix('data','issue'))
            else:assert max(seq('primary','mirror',k='complete'))<ix('flush','issue')[-1]<ix('flush','complete')[-1]
        return dict(epoch=n,drain=drain,roles=summary,total_write_sectors=covered)
    for line in t.splitlines():
        mark=re.search(r'WAVE_EPOCH_(BEGIN|ACK|DRAIN)=(\d+)',line)
        if mark:
            n=int(mark[2]);kind=mark[1]
            if kind in ('BEGIN','DRAIN'):
                assert epoch is None and n==len(rows)
                epoch=n;events=[];drain=kind=='DRAIN';continue
            assert epoch==n and not drain
            rows.append(push(n,events,False));epoch=None;events=[];continue
        if epoch is None:continue
        if 'block_rq_issue:' in line or 'block_rq_complete:' in line:
            hit=re.search(r'block_rq_(issue|complete):\s+(\d+),(\d+)\s+(\S+).*?\)\s+(\d+)\s+\+\s+(\d+)\s+',line)
            assert hit,line
            if hit[1]=='complete':
                err=re.search(r'\[(-?\d+)\]\s*$',line);assert err and err[1]=='0',line
            events.append((hit[1],hit[4],int(hit[5]),int(hit[6]),line))
    assert drain and epoch==calls//step and len(rows)==epoch
    rows.append(push(epoch,events,True))
    return dict(trace_count=int(count[1]),step=step,epochs=rows,trace=t,
                first_last_sector={k:[min(v),max(v)] for k,v in meta.items()})
