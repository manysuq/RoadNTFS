#!/usr/bin/env python3
"""Independent full trace replay and complete 4KiB Merkle prefix commitments.

Raw final SHA and selected full-prefix SHA are verified. Each real completed
FLUSH/FUA is additionally committed via an exact domain-separated SHA-256
Merkle tree over every raw 4KiB block, not falsely labelled a flat file SHA.
No input disk device, no live acquisition or filesystem mount.
"""
import argparse,collections,hashlib,json,os,re,stat
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--private-capture-root',type=Path,required=True,help='your authorized, unpacked generated synthetic capture; no OS disk')
a=p.parse_args()
D=a.private_capture_root.resolve(strict=True)
R=D/'capture'/'audit-si-01'
P=D/'reinstall-01-qemu-trace.log'
SIZE=1024**3;B=4096
SELECT=set(range(794,802))|{805}
def req(ok,msg):
    if not ok: raise ValueError(msg)
def H(b):return hashlib.sha256(b).digest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def flat(fd):
    h=hashlib.sha256()
    for off in range(0,SIZE,4*1024*1024):
        b=os.pread(fd,min(4*1024*1024,SIZE-off),off);req(len(b)==min(4*1024*1024,SIZE-off),'short raw replay read')
        h.update(b)
    return h.hexdigest()
class Tree:
    def __init__(self):
        self.n=SIZE//B;req(self.n&(self.n-1)==0,'power-of-two leaves')
        self.a=[None]*(2*self.n)
        self.a[self.n:]=[H(b'\x00'+bytes(B))]*self.n
        for i in range(self.n-1,0,-1):self.a[i]=H(b'\x01'+self.a[2*i]+self.a[2*i+1])
    def changed(self,fd,off,n):
        leaves=range(off//B,(off+n-1)//B+1)
        level=set()
        for i in leaves:
            b=os.pread(fd,B,i*B);req(len(b)==B,'short leaf')
            t=i+self.n;self.a[t]=H(b'\x00'+b);level.add(t//2)
        while level and min(level)>0:
            up=set()
            for i in level:self.a[i]=H(b'\x01'+self.a[2*i]+self.a[2*i+1]);up.add(i//2)
            level=up
    def root(self):return self.a[1].hex()
def qemu_trace():
    qreq=[];qreply=[]
    a=re.compile(r'nbd_send_request Sending request to server: \{ \.from = (\d+), \.len = (\d+), \.cookie = (\d+), \.flags = (0x[0-9a-f]+), \.type = (\d+) \([^)]+\) \}')
    b=re.compile(r'nbd_receive_simple_reply Got simple reply: \{ \.error = (\d+) \([^)]+\), cookie = (\d+) \}')
    for line in P.read_text().splitlines():
        m=a.fullmatch(line)
        if m:
            off,n,cookie,flags,cmd=m.groups();qreq.append((int(off),int(n),int(cookie),int(flags,16),int(cmd)));continue
        m=b.fullmatch(line)
        req(m is not None,'unrecognized independent QEMU trace row')
        qreply.append(tuple(map(int,m.groups())))
    return qreq,qreply
raw=R/'whole-replay.raw'
fd=os.open(raw,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
try:
    os.ftruncate(fd,SIZE);tree=Tree();first_sha=flat(fd)
    seq=0;pending=None;prev='0'*64;fences=[];nbytes=0;requests=[];replies=[];counts=collections.Counter();end=None;disc=False
    qreq,qreply=qemu_trace()
    expected={i:json.loads((R/(f'fence-{i}.json' if i!=794 else 'init-prefix.json')).read_text())['full_image_sha256'] for i in (794,795,798,801)}
    with open(R/'events.jsonl','rb') as lines, open(R/'payload.bin','rb') as payload:
        for i,line in enumerate(lines):
            e=json.loads(line);h=e.pop('event_sha256')
            req(e['event_index']==i and e['previous_sha256']==prev and H(canon(e)).hex()==h,'event binding mismatch')
            prev=h;kind=e['kind']
            if i==0:
                req(kind=='start' and e['capacity']==SIZE and e['initial_sha256']==first_sha,'initial geometry/hash mismatch')
                continue
            req(end is None,'event after end')
            if kind=='request':
                req(not disc and pending is None and e['seq']==seq and e['errno']==0,'failed/overlapping request')
                req(e['disk_completed_ns']>=e['start_ns'],'negative service interval')
                cmd=e['cmd'];fl=e['flags'];off=e['offset'];n=e['length'];cookie=int(e['cookie'],16)
                req(cmd in (0,1,2,3),'unknown opcode')
                req(e['backing_fdatasync']==(cmd==3 or (cmd==1 and fl==1)),'incorrect fence marker')
                req(0<=off<=SIZE and 0<=n<=SIZE-off,'bounds')
                if cmd in (0,1):req(n>0 and off%512==n%512==0 and fl in ((0,1) if cmd==1 else (0,)),'invalid read/write')
                else:req(off==n==fl==0,'invalid control')
                requests.append((off,n,cookie,fl,cmd));counts[(cmd,fl)]+=1
                if cmd==1:
                    req(e['payload_offset']==nbytes,'non-contiguous payload')
                    b=payload.read(n);req(len(b)==n and H(b).hex()==e['payload_sha256'],'payload mismatch')
                    req(os.pwrite(fd,b,off)==n,'write short');tree.changed(fd,off,n);nbytes+=n
                if cmd==0: req(H(os.pread(fd,n,off)).hex()==e['read_sha256'],'read replay digest mismatch')
                if cmd==2:disc=True;seq+=1
                else:pending=e
            elif kind=='reply-sent':
                req(pending is not None and pending['seq']==e['seq']==seq and e['errno']==0,'reply mismatch')
                replies.append((e['errno'],int(pending['cookie'],16)))
                if pending['backing_fdatasync']:
                    row={'seq':seq,'cmd':pending['cmd'],'merkle_sha256_4k':tree.root()}
                    if seq in SELECT:
                        row['flat_sha256']=flat(fd)
                        if seq in expected:req(row['flat_sha256']==expected[seq],'selected flat prefix mismatch')
                    fences.append(row)
                pending=None;seq+=1
            elif kind=='end':end=e
            else:raise ValueError('unknown event')
        req(disc and pending is None and end and end['clean_disconnect'] and not end['tainted'] and not end['error'],'not clean capture')
        req(payload.read(1)==b'' and nbytes==end['payload_total'],'payload total mismatch')
    req(requests==qreq,'QEMU independent request tuple mismatch')
    req(replies==qreply,'QEMU independent reply sequence mismatch')
    final=flat(fd);req(final==end['final_observed_sha256'],'final raw SHA mismatch')
    print(json.dumps({'verified':True,'request_count':seq,'payload_bytes':nbytes,'qemu_independent_requests':len(qreq),'qemu_independent_replies':len(qreply),'initial_sha256':first_sha,'final_sha256':final,'event_chain_sha256':prev,'counts':{f'{k[0]}:{k[1]}':v for k,v in counts.items()},'fences':fences,'merkle_definition':'leaf=H(00||exact 4096 bytes); internal=H(01||left||right); all 262144 leaves in raw order; flat_sha256 is distinct and only selected'},indent=2))
finally:os.close(fd)
