#!/usr/bin/env python3
"""Independent read-only M8 latest-postimage merged kernel proof, no guest execution."""
import argparse,re
from pathlib import Path
from kernel_m2_review import B,L,verified,tail,digest_outside_log
from kernel_m6_group_review import image,locate,OLD,materialize
from kernel_m3_review import readtext,marker_desc
from kernel_m7_review import native

def history(n):
    out=[OLD];ops={};data=bytearray(OLD)
    for i in range(1,n+1):
        p=(i-1)%8
        off,len_=((0,16*B),(12*B,16*B),(24*B,8*B),(0,B))[p] if p<4 else ((i%32)*B,B)
        data[off:off+len_]=bytes((i*53+j*19+(j>>8)*7)%251+1 for j in range(len_));out.append(bytes(data));ops[i]=(off,len_)
    return out,ops

def raw_pending(seed,homes,raw,base,retired,total,hist,ops):
    assert 0<=retired<total and total-retired<=8
    owners=set()
    for seq in range(retired+1,total+1):
        off,len_=ops[seq];whole=materialize(seed,homes,hist[seq]);part=homes[off//B:(off+len_)//B]
        owner=marker_desc(raw,base,seq,part,whole,off,len_);owners.add(owner)
    assert len(owners)==1

def exact_old_or_latest(seed,homes,raw,base,before,after):
    old=new=unchanged=0;norm=bytearray(raw)
    for i,physical in enumerate(homes):
        v=raw[physical:physical+B];a=before[i*B:(i+1)*B];b=after[i*B:(i+1)*B]
        assert v in (a,b),(i,'unexpected intermediate/shadowed home postimage')
        if a==b:unchanged+=1
        elif v==a:old+=1
        else:new+=1
        norm[physical:physical+B]=seed[physical:physical+B]
    assert digest_outside_log(norm,base)==digest_outside_log(seed,base)
    return old,new,unchanged

def review(seed_dir,root):
    seed=image(seed_dir,'seed-32');homes=locate(seed)
    clean=image(root,'clean');loc=[i for i in range(0,len(clean)-B+1,B) if clean[i:i+8]==b'RNTFSR02' and verified(clean[i:i+B],b'RNTFSR02')]
    assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];assert not any(seed[base:base+L]);same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    hist,ops=history(80);assert len(set(homes))==32 and homes!=sorted(homes)
    assert same(clean,materialize(seed,homes,hist[-1])) and tail(clean,base)[1]==80
    text=native(root,'clean','clean.log');assert 'M7_80_DURABLE_ACKS_AND_OVERLAY' in text and 'PASS: full clean snapshot+suffix drain' in text
    for label in ('merge requires overlap','merge requires coalescing','same live SB may not switch merge off','actual durable merged final-block counters'):
        assert 'PASS: '+label in text,label
    omit,batches=[int(re.search(fr'^MERGED_{k}=(\d+)\s*$',text,re.M).group(1)) for k in ('OMITTED','BATCHES')]
    total=sum(n//B for _,n in ops.values());assert 0<omit<total and batches>0 and total-omit<=batches*32
    print(f'M8 actual clean 80 ACKs: total {total} logical postimages, {omit} shadowed omitted, {batches} completed merged batches, all 32 physically nonadjacent logical targets correct, native exact and raw all non-target unchanged')
    # Durable prefix: every home is exactly retired or later complete postimage;
    # no earlier version may reappear, no non-target mutation.
    raw=image(root,'cut');assert tail(raw,base)[1]==4;hist,ops=history(5)
    raw_pending(seed,homes,raw,base,4,5,hist,ops)
    o,n,u=exact_old_or_latest(seed,homes,raw,base,hist[4],hist[5]);log=readtext(root,'cut','cut.log')
    assert [int(z) for z in re.findall(r'^M7_ACK=(\d+)\s*$',log,re.M)]==list(range(1,6)) and 'PASS: actual merged prefix durable retirement observed' in log
    rec=image(root,'cut-recovery');assert same(rec,materialize(seed,homes,hist[-1])) and tail(rec,base)[1]==5;native(root,'cut-recovery','recover.log')
    print(f'M8 actual cut: durable retired prefix4 and exact CRC marker+postimage5 pending; raw retired/updated/unchanged homes {o}/{n}/{u}; native exact recovery')
    # Stronger witness than accepting arbitrary intermediate versions: merged
    # home writes may publish only final latest image for each distinct block.
    raw=image(root,'worker-fail');assert tail(raw,base)==(2,0);hist,ops=history(4)
    raw_pending(seed,homes,raw,base,0,4,hist,ops)
    old,new,unchanged=exact_old_or_latest(seed,homes,raw,base,hist[0],hist[4]);assert old>=1 and old+new+unchanged==32
    sec=int(re.search(r'sector = "(\d+)"',readtext(root,'worker-fail','fault.conf')).group(1));assert sec*512==homes[0]
    assert raw[homes[0]:homes[0]+B]==seed[homes[0]:homes[0]+B]
    log=readtext(root,'worker-fail','worker-fail.log');acks=[int(z) for z in re.findall(r'^M7_ACK=(\d+)\s*$',log,re.M)];assert acks==[1,2,3,4]
    io=re.search(fr'I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)',log);assert io and log.index('M7_ACK=4')<io.start() and 'redo checkpoint failed (-5)' in log
    labels=re.sub(r'\[\s*\d+\.\d+\]\[\s*[CT]\d+\] (?:rustntfs: redo checkpoint failed|Buffer I/O error).*?\n','',log)
    for label in ('merged home WRITE failure surfaced by fsync','syncfs latch','read latch','write latch'): assert 'PASS: '+label in labels
    rec=image(root,'worker-recovery');assert same(rec,materialize(seed,homes,hist[-1])) and tail(rec,base)[1]==4;native(root,'worker-recovery','recover.log')
    print(f'M8 actual merged home WRITE EIO after 4 ACKs: exact fault sector {sec}, home old/latest/unchanged {old}/{new}/{unchanged}, no intermediate shadowed image; old tail + exact 4 records and latch; exact native recovery')
    print('3/3 M8 actual guest evidence groups PASS; no new device operations or performance claims')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('seed',type=Path);p.add_argument('suite',type=Path);a=p.parse_args()
    if not a.seed.name.startswith('redo-bench-suite-') or not a.suite.name.startswith('redo-merge-suite-'):p.error('expected exact private fixture roots')
    review(a.seed,a.suite)
