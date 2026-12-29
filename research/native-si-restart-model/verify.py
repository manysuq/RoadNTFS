#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent byte construction and exhaustive synthetic outcome oracle."""
import argparse,collections,hashlib,json,struct,subprocess
from pathlib import Path
PAGE=4096
SECTOR=512
MASKS=range(256)
LSN=(2<<19)|((48*4096+64)//8)
PREV=(2<<19)|((47*4096+64)//8)
def p16(b,o,x):struct.pack_into('<H',b,o,x)
def p32(b,o,x):struct.pack_into('<I',b,o,x)
def p64(b,o,x):struct.pack_into('<Q',b,o,x)
def protect(decoded,usa,count,tag):
    b=bytearray(decoded)
    p16(b,4,usa);p16(b,6,count);p16(b,usa,tag)
    for i in range(1,count):
        end=i*512-2
        b[usa+i*2:usa+i*2+2]=decoded[end:end+2]
        p16(b,end,tag)
    return bytes(b)
def independently_construct():
    f=bytearray((i*37+11)&255 for i in range(PAGE))
    decoded=bytearray(f[:1024]);decoded[:136]=bytes(136);decoded[:4]=b'FILE'
    p16(decoded,4,48);p16(decoded,6,3)
    for o,x in [(16,1),(18,1),(20,56),(22,1),(76,24)]:p16(decoded,o,x)
    for o,x in [(24,136),(28,1024),(44,64),(56,0x10),(60,72),(72,48),(128,0xffffffff)]:p32(decoded,o,x)
    for o,x in [(80,131000000000000001),(88,132000000000000111),
                (96,132000000000000222),(104,131000000000000444)]:p64(decoded,o,x)
    decoded[112:128]=bytes((i*7+3)&255 for i in range(112,128))
    old=protect(decoded,48,3,0x1234)+bytes(f[1024:])
    newer=bytearray(decoded);p64(newer,8,LSN)
    p64(newer,88,132000000000123456);p64(newer,96,132000000000123789)
    new=protect(newer,48,3,0x1235)+bytes(f[1024:])
    log=bytearray(PAGE);log[:4]=b'RCRD';p64(log,8,LSN);p32(log,16,1)
    p16(log,20,1);p16(log,22,1);p16(log,24,232);p64(log,32,LSN)
    struct.pack_into('<QQQIHHIIH',log,64,LSN,PREV,0,120,1,0,1,24,0)
    struct.pack_into('<12Hq',log,112,7,7,40,40,80,40,24,1,56,32,0,2,16)
    struct.pack_into('<q',log,144,20)
    log[152:192]=newer[88:128];log[192:232]=decoded[88:128]
    intent=protect(log,40,9,0x3456)
    return old,new,intent
def mix(a,b,mask):
    return b''.join((b if mask&(1<<i) else a)[i*SECTOR:(i+1)*SECTOR] for i in range(8))
def compare(binary):
    old,new,intent=independently_construct()
    b=subprocess.check_output([str(binary.resolve())],text=True).splitlines()
    for line,label,expected in zip(b[:3],('OLD','NEW','INTENT'),(old,new,intent)):
        name,hexdata=line.split()
        assert name==label and bytes.fromhex(hexdata)==expected, name
    # Raw bytes independently compared, including all bystanders and USA.
    changed=[i for i,(a,z) in enumerate(zip(old,new)) if a!=z]
    allowed=set(range(8,16))|set(range(48,50))|set(range(88,104))|set(range(510,512))|set(range(1022,1024))
    assert set(changed)<=allowed and old[1024:]==new[1024:]
    logcuts={i:mix(b'\xff'*PAGE,intent,i) for i in MASKS}
    homecuts={i:mix(old,new,i) for i in MASKS}
    counts=collections.Counter(); seen=set()
    for line in b[3:]:
        w=line.split(); t=w[0]; key=tuple(w[:-1] if t!='F' else w[:3])
        assert key not in seen;seen.add(key)
        if t in ('L','V','H','U'):
            assert len(w)==3;mask=int(w[1]);assert mask in MASKS
            actual=w[2]
            expected={'L':'O','V':'N' if logcuts[mask]==intent else 'R',
                      'H':'A' if homecuts[mask]==new else 'N',
                      'U':'O' if homecuts[mask]==old else 'R'}[t]
        elif t=='I':
            assert len(w)==4;m,r=map(int,w[1:3]);assert m in MASKS and r in MASKS
            actual=w[3];expected='A' if mix(homecuts[m],new,r)==new else 'N'
        elif t=='C':
            assert len(w)==4 and w[1] in ('L','O','N') and 0<=int(w[2])<PAGE
            actual=w[3];which=w[1];i=int(w[2])
            source={'L':intent,'O':old,'N':new}[which]
            mutated=bytearray(source);mutated[i]^=1
            if which=='L':
                expected='R'  # exact native intent required
            else:
                # A flipped byte can *coincidentally* equal the entire
                # counterpart sector (the second FILE USA trailer).
                # The model accepts only exact complete allowed sectors,
                # not an assertion that arbitrary corruption is detectable.
                allowed=all(mutated[j:j+SECTOR] in (old[j:j+SECTOR],new[j:j+SECTOR])
                            for j in range(0,PAGE,SECTOR))
                expected=('A' if mutated==new else 'N') if allowed else 'R'
        elif t=='F':
            assert len(w)==8;s,m=map(int,w[1:3]);assert 0<=s<3 and 0<=m<8
            ok=m==7;phase=(s+1 if s<2 else 4) if ok else 5
            expect=[str(int(ok)),str(phase),str(int(ok and s==1)),
                    str(int(ok and s==2)),('O','N','A')[s]]
            assert w[3:]==expect,(w,expect)
            counts['F:'+('checked' if ok else 'failed')]+=1
            continue
        else: raise AssertionError(w)
        assert actual==expected,(w,expected)
        counts[t+(':'+w[1] if t=='C' else '')+':'+actual]+=1
    assert len(seen)==4*256+256*256+3*4096+3*8
    for t in ('L','V','H','U'):assert sum(v for k,v in counts.items() if k.startswith(t+':'))==256
    assert sum(v for k,v in counts.items() if k.startswith('I:'))==65536
    assert counts['C:L:R']==4096
    for c in ('O','N'):
        assert sum(v for k,v in counts.items() if k.startswith(f'C:{c}:'))==4096
        assert counts[f'C:{c}:R']==4095 and counts[f'C:{c}:N']==1
    assert counts['F:checked']==3 and counts['F:failed']==21
    return {'native_layout_bytes_compared':3*PAGE,'changed_home_bytes':len(changed),
        'by_stander_bytes_exact':3072,'update_lsn':LSN,'previous_lsn':PREV,
        'sha256':{k:hashlib.sha256(v).hexdigest() for k,v in [('old',old),('new',new),('intent',intent)]},
        'rows':len(seen),'outcomes':dict(sorted(counts.items())),
        'limitations':'host-only semantic model; 512B sector and trusted complete before/reachable decision assumptions; no native producer/replay or actual I/O'}
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--trace-bin',type=Path,required=True)
    print(json.dumps(compare(a.parse_args().trace_bin),indent=2))
