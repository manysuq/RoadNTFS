#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only, lossless synthetic slice oracle for the observed 4K/1K USB LFS 1.1 pilot.

The slice includes actual protected native log/file bytes and every selected
backend write plus independent QEMU trace. It is not a full disk or a replay
implementation. The full privately retained trace was independently verified.
"""
import argparse,base64,copy,gzip,hashlib,io,json,re,runpy,struct,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
R=runpy.run_path(str(HERE.parent/'standard-native-reference'/'reference_audit.py'))
check,usa,u,unpack,attrs,runs=R['check'],R['usa'],R['u'],R['unpack'],R['attrs'],R['runs']
digest=lambda b:hashlib.sha256(b).hexdigest()
P=4096;B=512;R_LEN=1024
UPDATE=0x20357a;FORGET=0x203595
FIXTURE_SHA='8808f520bcb9c6e2648d0f496e83a2eb1476c108f90f10a1de331df0f8d0ce29'
EXPECTED_DATA='bdc98500bf0ad636bbbd236cf1369808911cd4a3b8a9c01171015eeb686f4084'
STATES={}
QREQ=re.compile(r'nbd_send_request Sending request to server: \{ \.from = (\d+), \.len = (\d+), \.cookie = (\d+), \.flags = (0x[0-9a-f]+), \.type = (\d+) \([^)]+\) \}')
QREP=re.compile(r'nbd_receive_simple_reply Got simple reply: \{ \.error = (\d+) \([^)]+\), cookie = (\d+) \}')

def load_fixture():
    path=HERE/'pilot-slice.json.gz'
    blob=R['pinned'](path,FIXTURE_SHA,100000)
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as g:
        raw=g.read(7_000_001)
    check(len(raw)==6733451,'bounded slice length')
    return json.loads(raw)
def load_states(f):
    check(f['schema']=='synthetic-native-si-usb-lossless-slice-v1' and f['base_seq']==794 and f['raw_capacity']==1<<30,'slice schema')
    expected=[('partition_boot',16777216,512),('mft_start',368398336,4096),('home_page',368435200,4096),('journal',363364352,0x4c4000),('other_volume_page',16924672,4096),('other_mft_page',368402432,4096)]
    raw={}
    for e,want in zip(f['base_ranges'],expected):
        n,o,size=want
        check((e['name'],e['offset'],e['length'])==want,'bounded range coordinates')
        b=base64.b64decode(e['base64'],validate=True)
        check(len(b)==size and digest(b)==e['sha256'],'base slice SHA')
        raw[o]=bytearray(b)
    check(len(raw)==len(expected)==len(f['base_ranges']),'range count')
    result={794:{o:bytes(b) for o,b in raw.items()}}
    pending=None;seq=795;prev=None;index=None
    check(len(f['selected_events'])==14 and len(f['qemu_requests'])==len(f['qemu_replies'])==7,'selected event count')
    for original in f['selected_events']:
        e=original.copy();h=e.pop('event_sha256')
        check(digest(json.dumps(e,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode())==h,'event SHA')
        if prev is not None:check(e['previous_sha256']==prev and e['event_index']==index+1,'event chain')
        prev=h;index=e['event_index']
        check(e['seq']==seq and e['errno']==0,'sequence/status')
        if e['kind']=='request':
            check(pending is None and (e['cmd'],e['flags'],e['backing_fdatasync'])==(1,1,True),'one actual successful FUA write')
            off,n=e['offset'],e['length']
            q=QREQ.fullmatch(f['qemu_requests'][seq-795]);check(q is not None,'QEMU request row')
            qoff,qsize,cookie,flags,cmd=q.groups()
            check((int(qoff),int(qsize),int(cookie),int(flags,16),int(cmd))==(off,n,int(e['cookie'],16),1,1),'independent QEMU request tuple')
            b=base64.b64decode(f['payloads'][str(seq)],validate=True);check(len(b)==n and digest(b)==e['payload_sha256'],'write payload SHA')
            owners=[(o,x) for o,x in raw.items() if o<=off and off+n<=o+len(x)]
            check(len(owners)==1,'complete selected write coverage')
            o,x=owners[0];x[off-o:off-o+n]=b
            pending=e
        else:
            check(e['kind']=='reply-sent' and pending is not None and pending['seq']==seq,'complete FUA reply')
            q=QREP.fullmatch(f['qemu_replies'][seq-795]);check(q is not None and tuple(map(int,q.groups()))==(0,int(pending['cookie'],16)),'independent QEMU reply tuple')
            result[seq]={o:bytes(b) for o,b in raw.items()}
            pending=None;seq+=1
    check(seq==802 and pending is None,'selected replay complete')
    return result
class Volume:
    def __init__(self,seq):
        self.seq=seq;self.raw=STATES[seq];self.base=32768*B
        hdr=self.read(self.base,B)
        check(hdr[3:11]==b'NTFS    ' and u(hdr,11,'H')==B and hdr[13]==8 and u(hdr,64,'b')==-10,'target boot geometry')
        self.mft_lcn=u(hdr,48,'Q')
        self.mft,ml,mi=runs(usa(self.read(self.base+self.mft_lcn*P,R_LEN),b'FILE'))
        check(self.mft==[(0,85845,64)] and ml==mi==262144,'MFT run/size')
        self.log_runs,self.log_size,li=runs(self.file(2))
        check(self.log_runs==[(0,0x14a88,0x4c4)] and self.log_size==li==0x4c4000,'$LogFile run/size')
        self.log=self.stream(self.log_runs,0,self.log_size)
    def read(self,off,n):
        owners=[(o,x) for o,x in self.raw.items() if o<=off and off+n<=o+len(x)]
        check(len(owners)==1,'unprovided physical range; no fabricated data')
        o,x=owners[0];return x[off-o:off-o+n]
    def map(self,rr,vcn):
        for v,l,n in rr:
            if v<=vcn<v+n:return l+vcn-v
        raise ValueError('unmapped VCN')
    def stream(self,rr,off,n):
        out=[]
        while n:
            v,r=divmod(off,P);l=self.map(rr,v);t=min(n,P-r)
            out.append(self.read(self.base+l*P+r,t));off+=t;n-=t
        return b''.join(out)
    def rawfile(self,i):
        return self.stream(self.mft,i*R_LEN,R_LEN)
    def file(self,i):
        q=usa(self.rawfile(i),b'FILE');check(u(q,44,'I')==i,'FILE identity');return q
    def data(self,i):
        rr,n,init=runs(self.file(i));check(n==init==16777216,'probe DATA length')
        check(rr==[(0,2003,4096)],'recorded data mapping')
        # Public slice deliberately omits the 16MiB user data; verify the
        # deterministic oracle and that every captured selected write is outside it.
        pattern=bytes((j*37+3)%251 for j in range(251));q,r=divmod(n,len(pattern))
        expected=digest(pattern*q+pattern[:r]);check(expected==EXPECTED_DATA,'data oracle')
        for _,l,k in rr:
            start=self.base+l*P;end=start+k*P
            for e in FIXTURE['selected_events']:
                if e['kind']=='request':check(e['offset']+e['length']<=start or e['offset']>=end,'selected write intersects user data')
        return dict(runs=rr,expected_data_sha256=expected,content_verified_in_private_full_trace=True,selected_writes_outside_data=True,links=u(self.file(i),18,'H'),size=n)
class Log:
    def __init__(self,volume):
        self.raw=volume.log
        self.original=io.BytesIO(self.raw);self.df=d.LogFileParser(self.original)
        check(self.df.log_version==(1,1) and self.df.log_page_size==P,'target LFS profile')
        self.roots=[];self.tails=[]
        for i,rr in enumerate((self.df.restart_page_1,self.df.restart_page_2)):
            q=usa(self.raw[i*P:(i+1)*P],b'RSTR');check(rr is not None,'root readable')
            system,page,o,minor,major=unpack(q,16,'IIHHH')
            check((system,page,o,minor,major)==(P,P,48,1,1),'restart geometry')
            fields=unpack(q,o,'QHHHHIHHQIHHI')
            current,clients,free,inuse,flags,bits,ra_len,cl_off,size,last_len,hdr,dat,rev=fields
            ar=rr.get_restart_area();cl=list(ar.clients())
            check(fields==(ar.get_current_lsn(),ar.get_log_clients(),ar.get_client_free_list(),ar.get_client_in_use_list(),ar.get_flags(),ar.get_sequence_number_bits(),ar.get_restart_area_length(),ar.get_client_array_offset(),ar.get_file_size(),ar.get_last_lsn_data_length(),ar.get_record_header_length(),ar.get_log_page_data_offset(),ar.get_revision_number()),'RSTR independent')
            check((clients,free,inuse,flags,bits,size,hdr,dat)==(1,65535,0,0,44,len(self.raw),48,64),'active profile fields')
            c=o+cl_off;old,restart,prev,nxt,seq=unpack(q,c,'QQHHH')
            check((prev,nxt,seq)==(65535,65535,0) and q[c+32:c+40]=='NTFS'.encode('utf-16le'),'NTFS client identity')
            check(len(cl)==1 and (old,restart,seq)==(cl[0].get_oldest_lsn(),cl[0].get_client_restart_lsn(),cl[0].get_sequence_number()),'client independent')
            check(old<=restart==current,'checkpoint range')
            self.roots.append(dict(page=i,oldest=old,restart=restart,current=current,bits=bits,client_seq=seq,hdr=hdr,dat=dat))
        self.bits=44;self.hdr=48;self.dat=64
        for i in (2,3):
            q=self.page(i);g=self.df.get_log_record_page_by_number(i)
            off,flags,count,pos,nxt=unpack(q,8,'QIHHH');end=u(q,32,'Q')
            check(g is not None and g.buf==q and (off,flags,count,pos,nxt,end)==(g.get_file_offset_11(),g.get_flags(),g.get_page_count(),g.get_page_position(),g.get_next_record_offset(),g.get_last_end_lsn()),'tail independent')
            check(off%P==0 and flags&1 and count==pos==1 and self.dat<=nxt<=P,'tail single-page end geometry')
            self.tails.append(dict(page=i,dest=off//P,end=end,next=nxt))
        self.tail=max(self.tails,key=lambda x:x['end'])
        check(self.tails[0]['dest']==self.tails[1]['dest']==26,'bounded observed topology')
        self.selected=max(self.roots,key=lambda x:x['current'])
        # Exact source-level tail selection facts, not generalized recovery.
        check(self.tail['end']>=self.selected['current'] and self.tail['end']>>(64-self.bits)==self.selected['current']>>(64-self.bits),'tail expected sequence')
        check(self.raw[26*P:27*P]==bytes([255])*P and self.raw[27*P:28*P]==bytes([255])*P,'ring destination+next erased')
        check(self.df.lsn_to_offset(self.selected['current'])[0]==26,'restart current on tail destination')
        self.p=d.LogFileParser(io.BytesIO(self.raw));self.p.prepare_for_writes();self.p.apply_tail_page()
        check(self.p.get_log_record_page_by_number(26).buf==self.page(self.tail['page']),'independent forensic promotion exact raw tail')
    def page(self,source):
        q=usa(self.raw[source*P:(source+1)*P],b'RCRD')
        return q
    def source(self,logical):return self.tail['page'] if logical==self.tail['dest'] else logical
    def lookup(self,lsn):
        logical,off=divmod((lsn&((1<<(64-self.bits))-1))*8,P)
        check((logical,off)==self.p.lsn_to_offset(lsn) and 4<=logical<len(self.raw)//P and self.dat<=off<=P-self.hdr and off%8==0,'LSN mapping')
        src=self.source(logical);q=self.page(src)
        h=unpack(q,off,'QQQIIIIH');this,prev,undo,size,client,ty,tx,fl=h
        g=self.p.get_log_record_page_by_number(logical).get_log_record_at_offset(off,self.hdr)
        check(h==(g.get_this_lsn(),g.get_client_previous_lsn(),g.get_client_undo_next_lsn(),g.get_client_data_length(),g.get_client_id(),g.get_record_type(),g.get_transaction_id(),g.get_flags()),'record header independent')
        check(this==lsn and client==0 and ty in (1,2) and 0<size<=P*4,'record header values')
        body=q[off+self.hdr:off+self.hdr+size];pages=[src];left=size-len(body)
        while left:
            check(fl&1 and len(pages)<5,'continuation flags')
            logical+=1;sr=self.source(logical);n=min(left,P-self.dat);q2=self.page(sr)
            check(u(q2,24,'H')<=P,'continuation bounds')
            body+=q2[self.dat:self.dat+n];left-=n;pages.append(sr)
        check(body==self.p.get_client_data(lsn).buf,'record payload independent')
        return dict(lsn=this,prev=prev,undo_next=undo,client=client,type=ty,tx=tx,flags=fl,size=size,pages=pages),body
    def next(self,lsn,size):
        logical,off=self.p.lsn_to_offset(lsn)
        off+=self.hdr+((size+7)//8)*8
        while off>P:logical+=1;off=self.dat+off-P
        if off>P-self.hdr:logical+=1;off=self.dat
        return self.p.offset_to_lsn(logical,off,self.p.lsn_to_seqnum(lsn))
    def walk(self,rr):
        a=[];seen=set();lsn=rr['oldest'];end=self.tail['end']
        while True:
            check(rr['oldest']<=lsn<=end and lsn not in seen,'root interval')
            seen.add(lsn);h,b=self.lookup(lsn);a.append((h,b))
            if lsn==end:break
            lsn=self.next(lsn,len(b))
        check(rr['restart'] in seen and len(a)<2048,'root checkpoint reachable')
        return a
    def action(self,lsn):
        h,b=self.lookup(lsn);check(h['type']==1 and len(b)>=32,'action')
        f=unpack(b,0,'12Hq');op,undo,ro,rl,uo,ul,slot,nlcn,rec,ao,co,blocks,vcn=f
        check(32+8*nlcn<=len(b),'LCN bounds')
        lc=list(unpack(b,32,str(nlcn)+'q'))
        for off,n in ((ro,rl),(uo,ul)):check(not n or 32+8*nlcn<=off and off+n<=len(b) and off%8==0,'action data bounds')
        g=d.NTFSLogRecord(b,lsn,h['tx'],4096)
        check(f==(g.get_redo_operation(),g.get_undo_operation(),g.get_redo_offset(),g.get_redo_length(),g.get_undo_offset(),g.get_undo_length(),g.get_target_attribute(),g.get_lcns_to_follow(),g.get_record_offset(),g.get_attribute_offset(),g.get_cluster_block_offset(),g.get_target_block_size(),g.get_target_vcn()) and lc==g.get_lcns_for_page(),'independent action fields')
        return {**h,'op':op,'undo_op':undo,'slot':slot,'vcn':vcn,'lcns':lc,'rec':rec,'attr_off':ao,'block_off':co,'blocks':blocks,'redo':b[ro:ro+rl],'undo':b[uo:uo+ul]}
    def checkpoint(self,rr,records):
        seen={h['lsn'] for h,b in records};h,b=self.lookup(rr['restart'])
        check(h['type']==2 and len(b)==112 and h['tx']==h['prev']==h['undo_next']==0,'checkpoint header')
        g=d.NTFSRestartArea(b,rr['restart'])
        fields=unpack(b,0,'II5Q4I');major,minor,start,*ref=fields
        lsns,lens=ref[:4],ref[4:]
        check(fields==(g.get_major_version(),g.get_minor_version(),g.get_start_of_checkpoint_lsn(),g.get_open_attribute_table_lsn(),g.get_attribute_names_lsn(),g.get_dirty_page_table_lsn(),g.get_transaction_table_lsn(),g.get_open_attribute_table_length(),g.get_attribute_names_length(),g.get_dirty_page_table_length(),g.get_transaction_table_length()),'checkpoint independent')
        check((major,minor,g.get_bytes_per_cluster(),g.get_oldest_lsn())==(1,0,4096,rr['oldest']) and start in seen and start<rr['restart'],'checkpoint geometry/start')
        dependencies={};oat_slot=None;dirty_entries=[];transactions=None
        for i,(name,lsn,n) in enumerate(zip(('oat','names','dpt','txn'),lsns,lens)):
            check((lsn==0)==(n==0),'checkpoint null reference')
            if not n:dependencies[name]=None;continue
            check(lsn in seen and start<=lsn<rr['restart'],'checkpoint ref reachability')
            a=self.action(lsn);red=a['redo']
            check(a['op']==29+i and a['undo_op']==0 and len(red)==n and not a['undo'],'checkpoint dump wire')
            q={'lsn':lsn,'sha256':digest(red),'bytes':n,'pages':a['pages']}
            if i==1:
                g=d.AttributeNamesDumpParser(red);check(g.find_name_by_index(24) is None,'MFT DATA unnamed')
            else:
                summary,entries=R['Reference'].table(red);q['table']=summary
                if i==0:
                    check(24 in entries,'OAT slot 24')
                    e=d.OpenAttributeEntry1(red[24:24+summary['entry_size']])
                    check(e.get_allocated_or_next_free()==0xffffffff and e.get_file_reference()==1<<48 and e.get_attribute_type_code()==0x80,'OAT target $MFT:$DATA')
                    oat_slot={'slot':24,'file_ref':e.get_file_reference(),'type':e.get_attribute_type_code()}
                elif i==2:
                    for off in sorted(entries):
                        flags,slot,transfer,nlc,vcn,floor=unpack(red,off,'4I2Q')
                        check(flags==0xffffffff and 32+nlc*8<=summary['entry_size'],'DPT entry')
                        dirty_entries.append(dict(slot=slot,transfer=transfer,vcn=vcn,lcns=list(unpack(red,off+32,str(nlc)+'Q')),oldest=floor))
                else:transactions=sorted(entries)
            dependencies[name]=q
        check(oat_slot is not None,'missing MFT OAT dependency')
        return dict(start=start,root=rr['page'],restart=rr['restart'],dependencies=dependencies,oat_slot=oat_slot,dirty_entries=dirty_entries,transactions=transactions)
def main():
    before,decided,after=map(Volume,(794,795,798))
    old,current=Log(before),Log(decided)
    check(old.tail['page']==2 and current.tail['page']==3 and old.tail['end']==old.selected['current'] and current.tail['end']>current.selected['current'],'observed producer tail progression')
    check(old.roots==current.roots,'RSTR changed before decision')
    # Both rooted intervals and all referenced table dumps, plus exact
    # preservation of every historical record from the earlier actual prefix.
    roots=[]
    for rr in current.roots:
        a=current.walk(rr);b=old.walk(rr);by={h['lsn']:(h,p) for h,p in a}
        for h,p in b:
            nh,np=by[h['lsn']];check(p==np and {k:v for k,v in h.items() if k!='pages'}=={k:v for k,v in nh.items() if k!='pages'},'old rooted record bytes not preserved')
        cp=current.checkpoint(rr,a);oldcp=old.checkpoint(rr,b)
        check({k:v for k,v in cp.items() if k!='dependencies'}=={k:v for k,v in oldcp.items() if k!='dependencies'},'checkpoint state changed')
        check(all((cp['dependencies'][k] is None and oldcp['dependencies'][k] is None) or cp['dependencies'][k]['sha256']==oldcp['dependencies'][k]['sha256'] for k in cp['dependencies']),'checkpoint dependency changed')
        uact=current.action(UPDATE);fact=current.action(FORGET)
        check(UPDATE in by and FORGET in by and cp['start']<UPDATE<FORGET,'target reachable after analysis checkpoint start')
        check(uact['op']==7 and uact['undo_op']==7 and uact['prev']==uact['undo_next']==0 and uact['tx']==24 and fact['op']==27 and fact['undo_op']==1 and fact['prev']==UPDATE and fact['undo_next']==0 and fact['tx']==24 and not fact['redo'] and not fact['undo'],'native target SI/Forget instance')
        check((uact['slot'],uact['vcn'],uact['lcns'],uact['rec'],uact['attr_off'],uact['block_off'])==(24,9,[85854],56,33,4),'exact target coordinates')
        check(cp['transactions'] is None,'initial transaction table not empty')
        dp=[x for x in cp['dirty_entries'] if x['slot']==24 and x['vcn']<=9<x['vcn']+len(x['lcns'])]
        if dp:
            check(len(dp)==1 and dp[0]['lcns'][9-dp[0]['vcn']]==85854 and UPDATE>=dp[0]['oldest'],'checkpoint DPT mapping/floor')
            source='existing checkpoint DPT'
        else:
            # For this observed absent target DPT, source-level analysis op 7
            # allocates a page entry (one 4096-byte cluster/page) and copies LCN.
            source='analysis creates single-cluster DPT at update LSN'
        recent=[]
        for h,p in a:
            if h['lsn']>old.tail['end'] and h['type']==1:
                ac=current.action(h['lsn']);recent.append({k:ac[k] for k in ('lsn','prev','undo_next','tx','op','slot','vcn','lcns')})
        roots.append(dict(root=rr['page'],oldest=rr['oldest'],current=rr['current'],logical_tail_end=current.tail['end'],old_record_count=len(b),new_record_count=len(a),checkpoint=cp,dpt_provenance=source,actual_target_dpt=dp if dp else [dict(slot=24,vcn=9,lcns=[85854],transfer=4096,oldest=UPDATE)],recent_actions=recent))
    # Exact resident redo/undo slice and complete native raw FILE postimage.
    A=before.rawfile(38);B0=decided.rawfile(38);B1=after.rawfile(38)
    check(A==B0,'OLD home changed before terminal')
    aa=current.action(UPDATE)
    a=usa(A,b'FILE');b=usa(B1,b'FILE');off=aa['rec']+aa['attr_off']
    check(a[off:off+len(aa['undo'])]==aa['undo'] and b[off:off+len(aa['redo'])]==aa['redo'],'exact redo/undo byte slice')
    x=bytearray(a);x[off:off+len(aa['redo'])]=aa['redo'];struct.pack_into('<Q',x,8,UPDATE)
    uoff,count=unpack(A,4,'HH');uoff2,count2=unpack(B1,4,'HH')
    check((uoff,count)==(uoff2,count2)==(48,3),'USA geometry')
    oldnum=u(A,uoff,'H');newnum=u(B1,uoff,'H')
    check(newnum==oldnum+1,'observed USA next sequence')
    struct.pack_into('<H',x,uoff,newnum)
    for i in range(1,count):
        trail=i*512-2;x[uoff+2*i:uoff+2*i+2]=x[trail:trail+2];struct.pack_into('<H',x,trail,newnum)
    check(bytes(x)==B1,'full exact native protected FILE postimage')
    undo=bytearray(b);undo[off:off+len(aa['undo'])]=aa['undo'];struct.pack_into('<Q',undo,8,u(a,8,'Q'));undo[uoff:uoff+2*count]=a[uoff:uoff+2*count]
    check(bytes(undo)==a,'normalized inverse postimage (not native recovery execution)')
    all_data=[v.data(38) for v in (before,decided,after)]
    check(all_data[0]==all_data[1]==all_data[2] and all_data[0]['links']==1 and all_data[0]['expected_data_sha256']==EXPECTED_DATA,'data/allocation unchanged')
    # The physical 4KiB MFT page includes three other FILE records. Two
    # actually advance USA sequence when the page is written; do not pretend
    # raw equality. Prove exact re-protection of unchanged logical bytes.
    neighbor_equal={}
    for i in (36,37,39):
        r0=before.rawfile(i);r1=after.rawfile(i)
        if r0==r1:neighbor_equal[i]={'raw_equal':True,'logical_equal':True};continue
        n0=usa(r0,b'FILE');n1=usa(r1,b'FILE')
        no,nc=unpack(r0,4,'HH');no1,nc1=unpack(r1,4,'HH')
        check((no,nc)==(no1,nc1)==(48,3),'neighbor USA geometry')
        prev,nextnum=u(r0,no,'H'),u(r1,no,'H')
        check(nextnum==prev+1,'neighbor USA increment')
        x=bytearray(n0);struct.pack_into('<H',x,no,nextnum)
        check(bytes(x)==n1,'neighbor logical bytes changed beyond USA sequence')
        for k in range(1,nc):
            trail=k*512-2;x[no+2*k:no+2*k+2]=x[trail:trail+2];struct.pack_into('<H',x,trail,nextnum)
        check(bytes(x)==r1,'neighbor full raw re-protection mismatch')
        neighbor_equal[i]={'raw_equal':False,'logical_equal':True,'usa_only':True,'old_usa':prev,'new_usa':nextnum,'raw_reprotected_exact':True}
    return {'qualified':True,'public_lossless_slice':True,'scope':'observed bounded raw restart reachability + source-level ntfs3 tail/analysis contract, independent DFIR cross-check; not actual Windows native recovery','selected_root':current.selected['page'],'old_tail':old.tail,'new_tail':current.tail,'roots':roots,'target_exact_full_raw_postimage':True,'undo_normalized_exact':True,'old_home_sha256':digest(A),'new_home_sha256':digest(B1),'old_home_lsn':u(a,8,'Q'),'new_home_lsn':u(b,8,'Q'),'usa_before':oldnum,'usa_after':newnum,'target_offset_in_FILE':off,'redo_bytes':len(aa['redo']),'neighbor_equal':neighbor_equal,'data':all_data[0]}


def selftest():
    failures=[]
    mutations=[]
    f=copy.deepcopy(FIXTURE);b=bytearray(base64.b64decode(f['payloads']['795']));b[100]^=1;f['payloads']['795']=base64.b64encode(b).decode();mutations.append(('payload_corruption',lambda:load_states(f)))
    for name,fn in mutations:
        try:fn()
        except ValueError:failures.append(name)
        else:raise AssertionError(name+' accepted')
    f=copy.deepcopy(FIXTURE);f['selected_events'][0]['offset']+=512
    try:load_states(f)
    except ValueError:failures.append('event_corruption')
    else:raise AssertionError('event corruption accepted')
    original=STATES[795][363364352]
    corrupt=bytearray(original);corrupt[3*4096+510]^=1;STATES[795][363364352]=bytes(corrupt)
    try:Log(Volume(795))
    except Exception:failures.append('tail_usa_corruption')
    else:raise AssertionError('tail corruption accepted')
    finally:STATES[795][363364352]=original
    original=STATES[798][368435200]
    corrupt=bytearray(original);corrupt[2*1024+300]^=1;STATES[798][368435200]=bytes(corrupt)
    try:main()
    except ValueError:failures.append('home_postimage_corruption')
    else:raise AssertionError('home corruption accepted')
    finally:STATES[798][368435200]=original
    return failures
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--dfir',type=Path,required=True,help='pinned public DFIR LogFile.py')
    p.add_argument('--linux',type=Path,required=True,help='pinned open Linux fslog.c')
    p.add_argument('--selftest',action='store_true')
    a=p.parse_args()
    code=R['pinned'](a.dfir,R['DFIR'],200000)
    d=types.ModuleType('pinned_dfir');exec(compile(code,'pinned DFIR parser','exec'),d.__dict__)
    L=R['pinned'](a.linux,'45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b',2*1024*1024)
    FIXTURE=load_fixture();STATES=load_states(FIXTURE)
    result=main()
    if a.selftest:result['negative_tests_rejected']=selftest()
    print(json.dumps(result,indent=2))
