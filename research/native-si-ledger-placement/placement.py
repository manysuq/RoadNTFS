#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only bounded NTFS placement census, only synthetic regular-file inputs."""
import hashlib,struct,json
P=4096;R=1024;B=512;NAME='RoadNTFS-Authority-Lab';MAGIC=b'RNTLED01'
def req(x,m):
    if not x:raise ValueError(m)
def u(a,o,f):return struct.unpack_from('<'+f,a,o)[0]
def p(a,o,f,v):struct.pack_into('<'+f,a,o,v)
def sha(b):return hashlib.sha256(b).digest()
def fix(raw,magic):
    req(raw[:4]==magic and len(raw)%B==0,'signature')
    off,n=struct.unpack_from('<HH',raw,4)
    req(off>=8 and off+2*n<=510 and n==len(raw)//B+1,'USA bounds')
    q=bytearray(raw);tag=u(q,off,'H');req(tag not in (0,65535),'USA tag')
    for i in range(1,n):
        end=i*B-2;req(u(q,end,'H')==tag,'USA trailer');q[end:end+2]=q[off+2*i:off+2*i+2]
    return q
def protect(q):
    a=bytearray(q);off,n=struct.unpack_from('<HH',a,4);tag=u(a,off,'H')
    req(tag not in (0,65535),'USA tag')
    for i in range(1,n):
        end=i*B-2;a[off+2*i:off+2*i+2]=q[end:end+2];p(a,end,'H',tag)
    return bytes(a)
def bit(a,i):return i<len(a)*8 and bool(a[i//8]&(1<<(i%8)))
def runs(raw,off,end,lo,hi):
    cur=lo;lc=0;out=[];fields=[]
    while off<end:
        h=raw[off];off+=1
        if not h:
            req(cur==hi+1 and out,'mapping end VCN');return out,fields
        nl=h&15;no=h>>4;req(0<nl<=8 and no<=8 and off+nl+no<=end,'mapping bounds')
        count=int.from_bytes(raw[off:off+nl],'little');off+=nl;req(count>0 and cur+count<=hi+1,'mapping length')
        pos=off
        if no:lc+=int.from_bytes(raw[off:off+no],'little',signed=True);req(lc>=0,'negative LCN');lcn=lc
        else:lcn=None
        off+=no;out.append((cur,lcn,count));fields.append((pos,no));cur+=count
    raise ValueError('missing runlist end')
def attrs(q):
    start=u(q,20,'H');used=u(q,24,'I');allocated=u(q,28,'I')
    req(56<=start<=used-4<=R-4 and allocated==R,'FILE record bounds')
    x=start;out=[];ids=set()
    while x+4<=used:
        ty=u(q,x,'I')
        if ty==0xffffffff:return out
        n=u(q,x+4,'I');req(n>=24 and n%8==0 and x+n<=used,'attribute length')
        non=q[x+8];nl=q[x+9];no=u(q,x+10,'H');flags=u(q,x+12,'H');aid=u(q,x+14,'H')
        req(non in (0,1) and aid not in ids and (not nl or 16<=no and no+2*nl<=n),'attribute flags/name/ID')
        ids.add(aid);name=bytes(q[x+no:x+no+2*nl]).decode('utf-16le') if nl else ''
        a=dict(ty=ty,name=name,id=aid,flags=flags,non=bool(non),x=x,n=n)
        if non:
            req(n>=64,'nonresident header')
            lo,hi=struct.unpack_from('<QQ',q,x+16);ro=u(q,x+32,'H');cu=u(q,x+34,'H')
            alloc,size,init=struct.unpack_from('<QQQ',q,x+40)
            req(lo==0 and hi>=lo and 64<=ro<n and 0<=init<=size<=alloc and alloc%P==0 and (hi+1)*P==alloc,'bounded nonresident attribute')
            rr,fields=runs(q,x+ro,x+n,lo,hi);a.update(runs=rr,fields=fields,alloc=alloc,size=size,init=init,cu=cu)
        else:
            size=u(q,x+16,'I');vo=u(q,x+20,'H');req(24<=vo<=n and size<=n-vo,'resident value bounds');a.update(value=bytes(q[x+vo:x+vo+size]),vo=x+vo)
        out.append(a);x+=n
    raise ValueError('missing attribute terminator')
def one(aa,ty,name=''):
    z=[a for a in aa if a['ty']==ty and a['name']==name];req(len(z)==1,'attribute uniqueness');return z[0]
class Image:
    def __init__(self,raw):
        req(len(raw)==64*1024*1024,'bounded synthetic image size');self.raw=raw
        b=self.raw[:B];req(b[3:11]==b'NTFS    ' and u(b,11,'H')==B and b[13]==8 and u(b,64,'b')==-10 and u(b,68,'b')==1 and b[510:]==b'\x55\xaa','NTFS geometry')
        self.size=u(b,40,'Q')//8;req(self.size==16383,'volume bounds')
        req(b==self.raw[-B:],'boot backup mismatch');self.serial=u(b,72,'Q');self.mft_lcn=u(b,48,'Q');self.mirr=u(b,56,'Q')
        req(0<=self.mft_lcn<self.size and 0<=self.mirr<self.size,'boot MFT locators')
        q=fix(self.raw[self.mft_lcn*P:self.mft_lcn*P+R],b'FILE');aa=attrs(q)
        self.ma=one(aa,0x80);req(self.ma['non'] and self.ma['runs'][0]==(0,self.mft_lcn,self.ma['runs'][0][2]) and self.ma['init']%R==0,'MFT bootstrap map')
        self.nrec=self.ma['init']//R;req(66<=self.nrec<=4096,'bounded initialized MFT')
        self.mb=one(aa,0xb0);self.mbits=self.read_attr(self.mb)
        req(self.nrec<=len(self.mbits)*8 and not any(bit(self.mbits,i) for i in range(self.nrec,len(self.mbits)*8)),'MFT bitmap bounds')
        self.records={};self.all_raw={};self.owned={}
        for i in range(self.nrec):
            r=self.read_stream(self.ma,i*R,R);allocated=bit(self.mbits,i)
            if r==bytes(R):req(not allocated,'allocated empty FILE');continue
            f=fix(r,b'FILE');inuse=bool(u(f,22,'H')&1);req(inuse==allocated,'MFT bitmap / FILE IN_USE mismatch')
            if not inuse:continue
            req(u(f,44,'I')==i and u(f,16,'H')>0 and u(f,32,'Q')==0,'base FILE id/sequence')
            aa=attrs(f);req(not any(a['ty']==0x20 for a in aa),'attribute list unsupported in bounded census')
            self.records[i]=(f,aa);self.all_raw[i]=r
        req(all(i in self.records for i in (0,1,2,3,5,6,8,64,65)),'required records')
        mirror=one(self.records[1][1],0x80);req(mirror['non'] and mirror['runs']==[(0,self.mirr,1)] and mirror['init']==P,'mirrored MFT placement')
        req(self.read_attr(mirror)==b''.join(self.all_raw[i] for i in range(4)),'MFTMirr raw equality')
        self.va=one(self.records[6][1],0x80);self.vbits=self.read_attr(self.va)
        req(self.size<=len(self.vbits)*8,'volume allocation bitmap bounds')
        for i,(f,aa) in self.records.items():
            for a in aa:
                if not a['non']:continue
                req(a['flags']==0 and a['cu']==0,'unsupported nonresident compression/sparse/encryption flags')
                for v,l,n in a['runs']:
                    if l is None:
                        req(i==8 and a['ty']==0x80 and a['name']=='$Bad' and a['init']==0,'unexpected hole')
                        continue
                    req(0<=l<l+n<=self.size,'physical run outside volume')
                    for c in range(l,l+n):
                        req(bit(self.vbits,c),'run points to unallocated LCN')
                        req(c not in self.owned,'physical cluster alias')
                        self.owned[c]=(i,a['ty'],a['name'],a['id'])
        req(sum(bit(self.vbits,i) for i in range(self.size))==len(self.owned),'allocated clusters without canonical owner')
        v=one(self.records[3][1],0x70)['value'];req(len(v)==12 and v[8:10]==bytes((3,1)),'NTFS 3.1 volume')
        self.flags=u(v,10,'H');log=one(self.records[2][1],0x80);self.blank_log=self.read_attr(log)==bytes([255])*log['size']
    def map(self,a,o):
        v,r=divmod(o,P)
        for start,l,n in a['runs']:
            if start<=v<start+n:
                req(l is not None and 0<=l+v-start<self.size,'unmapped/sparse/outside stream')
                return (l+v-start)*P+r
        raise ValueError('VCN not mapped')
    def read_stream(self,a,o,n):
        req(0<=o<=o+n<=a['init'],'stream bounds');out=bytearray()
        while n:
            m=min(n,P-o%P);at=self.map(a,o);out+=self.raw[at:at+m];o+=m;n-=m
        return bytes(out)
    def read_attr(self,a):return self.read_stream(a,0,a['size']) if a['non'] else a['value']
    def file_offset(self,i):return self.map(self.ma,i*R)
    def entries(self,buf,at,limit):
        eo,sz,al=struct.unpack_from('<III',buf,at);req(16<=eo<sz<=al and at+al<=limit,'index header bounds')
        cursor=at+eo;out=[]
        while cursor+16<=at+sz:
            ref,n,keys,flags=struct.unpack_from('<QHHH',buf,cursor)
            req(n>=16 and n%8==0 and cursor+n<=at+sz and flags&~3==0,'index entry bounds')
            child=u(buf,cursor+n-8,'Q') if flags&1 else None
            if flags&2:
                req(keys==0 and cursor+n==at+sz,'index end');out.append((None,child,cursor));return out
            req(66<=keys<=n-16-(8 if child is not None else 0),'index name key bounds')
            key=buf[cursor+16:cursor+16+keys];nl=key[64];req(66+2*nl==keys,'index name length')
            name=bytes(key[66:]).decode('utf-16le');out.append(((ref,u(key,0,'Q'),name),child,cursor));cursor+=n
        raise ValueError('missing index terminator')
    def root_entries(self):
        f,aa=self.records[5];root=one(aa,0x90,'$I30')['value'];req(len(root)>=32 and u(root,0,'I')==0x30 and u(root,4,'I')==1 and u(root,8,'I')==P and root[28]==1,'root index type')
        a=one(aa,0xa0,'$I30');bm=one(aa,0xb0,'$I30')['value']
        req(a['non'] and a['size']==a['init']==P and bm==b'\x01\x00\x00\x00\x00\x00\x00\x00','bounded one root child')
        re=self.entries(root,16,len(root));req(len(re)==1 and re[0][0] is None and re[0][1]==0,'one root child')
        iraw=self.read_attr(a);x=fix(iraw,b'INDX');req(u(x,16,'Q')==0 and x[36]==0,'root child VCN/leaf')
        result=self.entries(x,24,len(x));req(all(c is None for z,c,o in result),'materialized single leaf only')
        return [r for r in result if r[0] is not None],a,x
    def layout(self):
        f,aa=self.records[64];seq=u(f,16,'H');req(u(f,18,'H')==1 and u(f,22,'H')==1,'ledger regular single hardlink')
        req(sorted((a['ty'],a['name']) for a in aa)==[(0x10,''),(0x30,''),(0x50,''),(0x80,'')],'bounded ledger attributes')
        fn=one(aa,0x30)['value'];si=one(aa,0x10)['value'];nl=fn[64];req(len(fn)==66+2*nl and bytes(fn[66:]).decode('utf-16le')==NAME,'ledger filename')
        req(u(si,32,'I')&0x4e00==0,'ledger compressed/reparse/encrypted')
        parent=u(fn,0,'Q');rootref=(u(self.records[5][0],16,'H')<<48)|5;req(parent==rootref,'ledger parent identity')
        entries,_,_=self.root_entries();match=[e for e,_,_ in entries if e[2].casefold()==NAME.casefold() or e[0]&((1<<48)-1)==64]
        ref=(seq<<48)|64;req(match==[(ref,parent,NAME)],'root index binding / conflicting alias')
        a=one(aa,0x80);req(a['non'] and a['flags']==0 and a['cu']==0 and a['size']==a['alloc']==a['init']==3*P,'ledger exact initialized allocation')
        clusters=[self.map(a,i*P)//P for i in range(3)]
        req(len(set(clusters))==3 and all(self.owned[c]==(64,0x80,'',a['id']) for c in clusters),'ledger extent ownership')
        return dict(serial=self.serial,cluster=P,sector=B,record=R,volume_clusters=self.size,
                    file=64,sequence=seq,parent=parent,name=NAME,attribute=a['id'],clusters=clusters,bytes=3*P)
    def ledger(self):return self.read_attr(one(self.records[64][1],0x80))
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def header(layout,nonce):
    req(len(nonce)==32,'enrollment nonce')
    x=bytearray(P);x[:8]=MAGIC;p(x,8,'I',1);p(x,12,'I',P);x[16:48]=sha(canonical(layout));x[48:80]=nonce
    x[-32:]=sha(x[:-32]);return bytes(x)
def admit(img,config,policy):
    try:
        l=img.layout();h=img.ledger()[:P]
        req(l==config['layout'] and h==header(l,config['nonce']) and sha(h)==config['header_sha'],'enrolled file/extent/nonce binding')
        req(policy['mode']=='linux-opt-in' and policy['exclusive_device'] and policy['no_foreign_writers'] and policy['vfs_reserved'] and policy['device_identity']==config['device_identity'] and policy['fault_unit']==P,'opt-in conditional ownership gates')
        req(img.flags==0 and img.blank_log,'normal dirty/nonblank native log refusal')
        req(img.ledger()[P:]==bytes(2*P),'nonempty ledger requires separate qualified stable restart lifecycle')
        return 'ADMIT_CONDITIONAL'
    except (ValueError,KeyError,IndexError,struct.error,UnicodeError):return 'REFUSE'
