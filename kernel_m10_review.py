#!/usr/bin/env python3
"""Independent read-only review of M10 actual PREFLUSH/FUA guest trace and raw recovery."""
import argparse,re,struct
from pathlib import Path
from kernel_m2_review import B,L,load,tail,verified,digest_outside_log
from kernel_m3_review import source_mapping,marker_desc,native_ok,readtext
from kernel_m6_group_review import image,locate,materialize,FIRST,native_ok as group_native

def trace_verify(log,stage,payload,marker):
    s=log.split('M10_TRACE_BEGIN',1)[1].split('M10_TRACE_END',1)[0]
    issue=re.compile(r'block_rq_issue:\s+(\d+,\d+) (\w+) (\d+) \(\) (\d+) \+ (\d+)')
    done=re.compile(r'block_rq_complete:\s+(\d+,\d+) (\w+) \(\) (\d+) \+ (\d+).*?\[(-?\d+)\]')
    events=[]
    for line in s.splitlines():
        if m:=issue.search(line): dev,flag,size,sector,count=m.groups();events.append(('i',dev,flag,int(sector),int(count),None))
        elif m:=done.search(line):dev,flag,sector,count,err=m.groups();events.append(('c',dev,flag,int(sector),int(count),int(err)))
    def index(pred):return next(i for i,e in enumerate(events) if pred(e))
    wp=index(lambda e:e[0]=='i' and e[2].startswith('W') and e[3]==payload and e[4]==264)
    dev=events[wp][1];events=[e for e in events if e[1]==dev]
    wp=index(lambda e:e[0]=='i' and e[2].startswith('W') and e[3]==payload and e[4]==264)
    cp=index(lambda e:e[0]=='c' and e[2].startswith('W') and e[3]==payload and e[4]==264 and e[5]==0)
    fs=[(i,e) for i,e in enumerate(events) if e[2].startswith('F')];fi=[i for i,e in fs if e[0]=='i'];fc=[(i,e[5]) for i,e in fs if e[0]=='c']
    wm=[i for i,e in enumerate(events) if e[0]=='i' and e[2].startswith('W') and e[3]==marker]
    cm=[(i,e[4],e[5]) for i,e in enumerate(events) if e[0]=='c' and e[2].startswith('W') and e[3]==marker]
    assert wp<cp<fi[0]<fc[0][0]
    if stage=='preflush':
        assert len(fi)==len(fc)==1 and fc[0][1]==-5 and not wm and len(cm)==1 and cm[0][2]==-5 and fc[0][0]<cm[0][0]
        print('M10 actual guest trace preflush: payload completed 0, first FLUSH complete -5, NO marker WRITE issue; original marker BIO EIO propagated')
    else:
        assert stage=='postflush' and len(fi)==len(fc)==2 and fc[0][1]==0 and fc[1][1]==-5 and len(wm)==1 and len(cm)==2
        assert fc[0][0]<wm[0]<cm[0][0]<fi[1]<fc[1][0]<cm[1][0] and cm[0][1:]==(8,0) and cm[1][2]==-5
        print('M10 actual guest trace emulated postflush: payload0 → FLUSH0 → marker WRITE issue+complete0 → second FLUSH -5 → original marker BIO EIO')

def review(m2,seeds,suite):
    source,base,home=source_mapping(m2);same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    raw=load(suite,'clean');want=bytearray(source);want[home:home+32*B]=b'\x8f'*(32*B);want[home+255123-17:home+255123]=b'\x55'*17
    assert same(raw,want) and tail(raw,base)[1]==42;native_ok(suite,'clean','clean.log');s=readtext(suite,'clean','clean.log');assert 'M10_QUEUE_fua=0' in s and 'M10_QUEUE_write_cache=write back' in s and re.search(r'^FUA_MARKERS=41\s*$',s,re.M)
    assert 'PASS: actual durable FUA marker counter' in s and 'PASS: same live SB may not switch FUA marker off' in s
    print('M10 clean 41 actual marker BIOs, wrap+partial/EOF raw exact, queue write back/fua=0: FUA emulated by actual block layer, not hardware claim')
    raw=load(suite,'max-cut');assert same(raw,source) and tail(raw,base)==(3,1)
    want=bytearray(source);want[home:home+32*B]=b'\xd5'*(32*B);targets=[home+i*B for i in range(32)];marker_desc(raw,base,2,targets,want,0,32*B)
    s=readtext(suite,'max-cut','max-cut.log');assert b'experimental_redo_marker_fua' in (suite/'max-cut'/'root'/'init').read_bytes() and s.index('PASS: maximum 32 data blocks + descriptor durable ACK')<s.index('PASS: durable ACK fences')<s.index('REDO_M3_POWER_CUT_READY')
    rec=load(suite,'max-recovered');assert same(rec,want) and tail(rec,base)[1]==2;native_ok(suite,'max-recovered','recover-max.log')
    print('M10 max ACK+cut: all 32 exact CRC postimages, old raw home, exact native recovery')
    desc=base+(2+34)*B;marker=desc+33*B
    for stage in ('payload','preflush','marker','postflush'):
        member=stage+'-fail';raw=load(suite,member);s=readtext(suite,member,member+'.log');assert same(raw,source) and tail(raw,base)==(3,1)
        mb=raw[marker:marker+B];valid=verified(mb,b'RNTFRC02') and u64(mb,64)==2
        assert valid==(stage=='postflush'),stage
        labels=re.sub(r'\[\s*\d+\.\d+\]\[\s*[CT]\d+\] Buffer I/O error.*?\n','',s);assert 'PASS: fsync error latch' in labels and 'PASS: read refused after failed batch' in labels and 'REDO_M3_POWER_CUT_READY' in labels
        assert 'PASS: maximum 32 data blocks + descriptor durable ACK' not in s
        if stage=='payload':
            assert 'RNTFS_REDO_FUA_MARKER_FAILED' not in s and re.search(fr'I/O error, dev vda, sector {desc//512} op 0x1:\(WRITE\).*phys_seg 33\b',s)
        else:
            assert f'RNTFS_REDO_FUA_MARKER_FAILED sector={marker//512} err=-5' in s and 'PASS: actual FUA marker/barrier error before ACK' in labels
            if stage=='marker':assert re.search(fr'I/O error, dev vda, sector {marker//512} op 0x1:\(WRITE\)',s)
            else:trace_verify(s,stage,desc//512,marker//512)
        if valid:marker_desc(raw,base,2,targets,want,0,32*B)
        rec=load(suite,stage+'-recovery');assert same(rec,want if valid else source) and tail(rec,base)[1]==(2 if valid else 1)
        if valid:native_ok(suite,stage+'-recovery','recover-max.log')
        else:assert 'PASS: independent NTFS3 reopen' in readtext(suite,stage+'-recovery','recover-old.log')
        print(f'M10 {stage} error before any ACK: valid certificate={valid}, exact native {"NEW (complete unacknowledged)" if valid else "OLD"}')
    seed=image(seeds,'seed-32');homes=locate(seed);raw=image(suite,'group-cut');loc=[i for i in range(0,len(raw)-B+1,B) if raw[i:i+8]==b'RNTFSR02' and verified(raw[i:i+B],b'RNTFSR02')];assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    assert tail(raw,base)==(2,0) and same(raw,seed);want=materialize(seed,homes,FIRST);marker_desc(raw,base,1,homes,want,0,32*B)
    s=readtext(suite,'group-cut','group-cut.log');assert 'experimental_redo_marker_fua' in s and 'BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED' in s
    rec=image(suite,'group-recovered');assert same(rec,want) and tail(rec,base)[1]==1;group_native(suite,'group-recovered','recover-new.log')
    print('M10 actual adjacent pair: one exact FUA marker, two ACK/fences, all scattered postimages, raw old and native new')
    print('7/7 actual M10 kernel evidence groups PASS, separate trace verifies true ordered FLUSH errors; no hardware FUA or speed claim')
def u64(b,at):return struct.unpack_from('<Q',b,at)[0]
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('m2',type=Path);p.add_argument('seeds',type=Path);p.add_argument('suite',type=Path);a=p.parse_args()
    if not a.m2.name.startswith('redo-m2-suite-') or not a.seeds.name.startswith('redo-bench-suite-') or not a.suite.name.startswith('redo-fua-suite-'):p.error('expected disposable fixture roots')
    review(a.m2,a.seeds,a.suite)
