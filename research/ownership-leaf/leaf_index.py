#!/usr/bin/env python3
"""Normal publication/read contract for a separate demand-scrub profile.
A self-contained decision carries ≤128 checksum patches; four double-bank
4 KiB leaves store the baseline table. No crypto or hostile-data claim.
"""
from dataclasses import dataclass
import struct,zlib,random,json
from collections import Counter
N=4096;B=4096;PER=B//4;L=N//PER;MAXPATCH=128
def crc(x):return zlib.crc32(x)&0xffffffff
def encode_leaf(values):return struct.pack('<1024I',*values)
def words(blob):return list(struct.unpack('<1024I',blob))
@dataclass(frozen=True)
class Decision:
    epoch:int
    banks:tuple
    roots:tuple
    overlay:tuple
    whole:int
    def encode(self):
        # This is the extension payload ONLY, not an on-disk replacement for D.
        assert len(self.banks)==len(self.roots)==L and len(self.overlay)<=MAXPATCH
        out=bytearray(struct.pack('<8sQIBBH4I',b'RNLEAF01',self.epoch,self.whole,
                                 sum(x<<i for i,x in enumerate(self.banks)),L,len(self.overlay),*self.roots))
        prev=-1
        for v,c in self.overlay:
            assert prev<v<N;out+=struct.pack('<HI',v,c);prev=v
        return bytes(out)
    @classmethod
    def decode(cls,b):
        base=struct.Struct('<8sQIBBH4I');tag,e,h,bits,n,npatch,*roots=base.unpack_from(b)
        assert tag==b'RNLEAF01' and bits<(1<<L) and n==L and npatch<=MAXPATCH and len(b)==base.size+npatch*6
        tuples=tuple(struct.iter_unpack('<HI',b[base.size:]))
        d=cls(e,tuple((bits>>i)&1 for i in range(L)),tuple(roots),tuples,h);assert d.encode()==b;return d
class Index:
    def __init__(self,table):
        assert len(table)==N
        self.storage={};roots=[]
        for i in range(L):
            v=encode_leaf(table[PER*i:PER*(i+1)]);self.storage[i,0]=v;roots.append(crc(v))
        self.current=Decision(0,(0,)*L,tuple(roots),(),crc(b''.join(self.storage[i,0] for i in range(L))))
    def reconstruct(self,d):
        vals=[]
        for i,(bank,expected) in enumerate(zip(d.banks,d.roots)):
            raw=self.storage[i,bank];assert crc(raw)==expected;vals+=words(raw)
        for v,c in d.overlay:vals[v]=c
        assert crc(b''.join(encode_leaf(vals[k:k+PER]) for k in range(0,N,PER)))==d.whole
        return vals
    def publish(self,change):
        d=self.current;table=self.reconstruct(d);old=dict(d.overlay);bank=list(d.banks);root=list(d.roots)
        for v,c in change.items():
            assert 0<=v<N;table[v]=c
            baseline=struct.unpack_from('<I',self.storage[v//PER,bank[v//PER]],4*(v%PER))[0]
            if baseline==c:old.pop(v,None)
            else:old[v]=c
        stores={}
        while len(old)>MAXPATCH:
            counts=Counter(v//PER for v in old);i=min(counts,key=lambda j:(-counts[j],j))
            data=encode_leaf(table[PER*i:PER*(i+1)]);bank[i]^=1;root[i]=crc(data)
            # Never overwrite the currently selected leaf. All staged leaf
            # stores share the existing DATA fence before the decision.
            assert bank[i]!=d.banks[i];stores[i,bank[i]]=data
            old={v:c for v,c in old.items() if v//PER!=i}
        total=crc(b''.join(encode_leaf(table[j:j+PER]) for j in range(0,N,PER)))
        candidate=Decision(d.epoch+1,tuple(bank),tuple(root),tuple(sorted(old.items())),total)
        before=self.reconstruct(d);self.storage.update(stores)
        assert self.reconstruct(d)==before
        assert len(candidate.encode())<=2428
        self.current=Decision.decode(candidate.encode())
        assert self.reconstruct(self.current)==table
        return len(stores),len(old)
def main():
    report=[]
    for mode in ('repeat_pair','moving_adjacent','uniform_two','window16','mixed'):
        rng=random.Random(27710);physical=[rng.randbytes(B) for _ in range(N)]
        seed=[crc(x) for x in physical];ix=Index(seed);stored=peak=0;direct_checks=0
        for e in range(192):
            if mode=='repeat_pair':vs=[17,3000]
            elif mode=='moving_adjacent':vs=[e*2,e*2+1]
            elif mode=='uniform_two':vs=rng.sample(range(N),2)
            elif mode=='window16':vs=rng.sample([16+97*j for j in range(16)],2)
            else:vs=[17,3000] if e%10<8 else rng.sample(range(N),2)
            changed={}
            for v in vs:
                physical[v]=rng.randbytes(B);changed[v]=crc(physical[v])
            writes,n=ix.publish(changed);stored+=writes;peak=max(peak,n)
            if (e+1)%16==0:
                # A normal cold reader verifies the complete COUNTERPART
                # index, checks selected real pages before return, and can
                # request a full original DATA scrub explicitly.
                current=ix.reconstruct(Decision.decode(ix.current.encode()))
                for v in vs+rng.sample(range(N),4):assert current[v]==crc(physical[v]);direct_checks+=1
                if (e+1)%64==0:assert current==[crc(x) for x in physical]
        report.append({'trace':mode,'commits':192,'useful_bytes':192*2*B,'additional_leaf_writes':stored,
                       'additional_leaf_bytes':stored*B,'peak_inline_entries':peak,'explicit_read_checks':direct_checks,
                       'cold_checksum_index_bytes':L*B,'full_scrub_data_bytes':N*B})
    print(json.dumps({'scope':'normal in-memory representation only; device latency, crash, VFS read delivery NOT tested','trace':report},indent=2))
if __name__=='__main__':main()
