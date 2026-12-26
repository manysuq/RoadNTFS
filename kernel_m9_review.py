#!/usr/bin/env python3
"""Read-only independent completed M9 aligned/partial/combined borrowed input evidence."""
import argparse,re,struct
from pathlib import Path
from kernel_m2_review import B,L,load,tail,verified,digest_outside_log
from kernel_m3_review import source_mapping,marker_desc,native_ok,readtext
from kernel_m6_group_review import image,locate,materialize,FIRST,native_ok as group_native

def review(m2,seeds,m9):
    source,base,home=source_mapping(m2);same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    initial=bytearray((i*37+(i>>9)+13)%251 for i in range(32*B));initial[13:13+2*B]=bytes((i*19+73)%251 for i in range(2*B));assert source[home:home+32*B]==initial
    raw=load(m9,'clean');want=bytearray(source)
    for i in range(24):
        off=B-13+(i%4)*19;want[home+off:home+off+B+27]=bytes([0x40+i])*(B+27)
    want[home:home+32*B]=b'\x8f'*(32*B);want[home+255123-17:home+255123]=b'\x55'*17
    assert same(raw,want) and tail(raw,base)[1]==42
    # Entire physical EOF slack to rounded block preserved, not just logical bytes.
    slack=(-255123)%B;assert slack>0 and raw[home+255123:home+255123+slack]==source[home+255123:home+255123+slack]
    native_ok(m9,'clean','clean.log');s=readtext(m9,'clean','clean.log')
    cnt=[int(re.search(fr'^BORROW_{key}=(\d+)\s*$',s,re.M).group(1)) for key in ('FULL','PARTIAL','SCRATCH')];assert cnt==[16,25,40]
    assert s.count('PASS: repeated durable fences')==16 and s.count('PASS: durable async redo write ACK')==25 and 'PASS: actual aligned borrowed inputs, partial work and warmed scratch' in s
    print(f'M9 actual clean: {cnt[0]} full aligned +{cnt[1]} partial commits, {cnt[2]} scratch borrowed, 41 total; raw full image unchanged outside targets/log including {slack}B EOF slack, exact native')
    raw=load(m9,'max-cut');assert same(raw,source) and tail(raw,base)==(3,1)
    want=bytearray(source);want[home:home+32*B]=b'\xd5'*(32*B);marker_desc(raw,base,2,[home+i*B for i in range(32)],want,0,32*B)
    s=readtext(m9,'max-cut','max-cut.log');assert b'experimental_redo_borrow_input' in (m9/'max-cut'/'root'/'init').read_bytes() and s.index('PASS: maximum 32 data blocks + descriptor durable ACK')<s.index('PASS: durable ACK fences')<s.index('REDO_M3_POWER_CUT_READY')
    rec=load(m9,'max-recovered');assert same(rec,want) and tail(rec,base)[1]==2;native_ok(m9,'max-recovered','recover-max.log')
    print('M9 actual borrowed aligned 128KiB ACK+fences: 32 exact CRC postimages and old raw home before cut; exact native new')
    raw=load(m9,'payload-fail');assert same(raw,source) and tail(raw,base)==(3,1);desc=base+(2+34)*B
    marker=raw[desc+33*B:desc+34*B];assert not(verified(marker,b'RNTFRC02') and struct.unpack_from('<Q',marker,64)[0]==2)
    sector=int(re.search(r'sector = "(\d+)"',readtext(m9,'payload-fail','fault.conf')).group(1));assert sector*512==desc
    s=readtext(m9,'payload-fail','payload-fail.log');assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\).*phys_seg 33\b',s)
    labels=re.sub(r'\[\s*\d+\.\d+\]\[\s*[CT]\d+\] Buffer I/O error.*?\n','',s)
    assert 'PASS: actual merged descriptor/payload error before marker' in labels and 'PASS: fsync error latch' in labels and 'PASS: read refused after failed batch' in labels and 'REDO_M3_POWER_CUT_READY' in labels
    rec=load(m9,'payload-recovered');assert same(rec,source) and tail(rec,base)[1]==1;assert 'PASS: independent NTFS3 reopen' in readtext(m9,'payload-recovered','recover-old.log')
    print(f'M9 actual borrowed aligned merged descriptor+payload WRITE EIO sector {sector}, 33 physical segments, no marker/no home mutation, no new ACK, exact native old')
    seed=image(seeds,'seed-32');homes=locate(seed);raw=image(m9,'group-cut')
    loc=[i for i in range(0,len(raw)-B+1,B) if raw[i:i+8]==b'RNTFSR02' and verified(raw[i:i+B],b'RNTFSR02')];assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];assert not any(seed[base:base+L]);same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    assert tail(raw,base)==(2,0) and same(raw,seed);want=materialize(seed,homes,FIRST);marker_desc(raw,base,1,homes,want,0,32*B)
    for j in range(2,9):assert not verified(raw[base+(2+34*(j-1)+33)*B:base+(2+34*j)*B],b'RNTFRC02')
    s=readtext(m9,'group-cut','group-cut.log');assert 'experimental_redo_borrow_input,experimental_group_commit' in s and 'BOTH_SYNCHRONOUS_PWRITE_SUCCEEDED' in s and 'BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED' in s
    rec=image(m9,'group-recovered');assert same(rec,want) and tail(rec,base)[1]==1;group_native(m9,'group-recovered','recover-new.log')
    print('M9 actual two adjacent 64KiB combined captured-kernel input ACK/fences: exactly one 32-postimage marker, physically scattered plan, raw old before cut, native exact new')
    print('4/4 M9 actual kernel evidence groups PASS; no new device activity')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('m2',type=Path);p.add_argument('seeds',type=Path);p.add_argument('m9',type=Path);a=p.parse_args()
    if not a.m2.name.startswith('redo-m2-suite-') or not a.seeds.name.startswith('redo-bench-suite-') or not a.m9.name.startswith('redo-borrow-suite-'):p.error('expected exact disposable private fixture roots')
    review(a.m2,a.seeds,a.m9)
