#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual allocated regular NTFS image + independent tools + abstract lifecycle oracle."""
import argparse,fcntl,hashlib,json,os,re,secrets,struct,subprocess,sys,tempfile
from pathlib import Path
import placement as p
import lifecycle as l
P=p.P;B=p.B;R=p.R
def req(x,m):
    if not x:raise ValueError(m)
def mutrec(raw,img,i,change):
    f=bytearray(img.records[i][0]);change(f);r=p.protect(f);off=img.file_offset(i);raw[off:off+R]=r
    if i<4:raw[img.mirr*P+i*R:img.mirr*P+(i+1)*R]=r
def setbit(raw,off,i,on):
    j=off+i//8
    raw[j]=(raw[j]|(1<<(i%8))) if on else (raw[j]&~(1<<(i%8)))
def tcmd(tools,env,*args):
    r=subprocess.run([str(tools/args[0]),*map(str,args[1:])],env=env,capture_output=True)
    req(r.returncode==0,r.stderr.decode(errors='replace'));return r.stdout
def setup(d,tools,env):
    img=d/'placement.ntfs';payload=d/'ledger.payload';other=d/'other.payload'
    with img.open('xb') as f:f.truncate(64*1024*1024)
    payload.write_bytes(bytes(3*P));other.write_bytes(bytes(range(256))*32)
    req(img.is_file() and not img.is_symlink() and img.stat().st_size==64*1024*1024,'new regular synthetic image')
    tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-LAB',img)
    tcmd(tools,env,'ntfscp',img,payload,'/'+p.NAME)
    tcmd(tools,env,'ntfscp',img,other,'/Unrelated-Lab')
    tcmd(tools,env,'ntfscp','-N','AltProof',img,other,'/Unrelated-Lab')
    baseline=p.Image(img.read_bytes());enrollment=baseline.layout()
    nonce=secrets.token_bytes(32);h=p.header(enrollment,nonce);payload.write_bytes(h+bytes(2*P))
    # Write through the native userspace file allocation path, not raw LCN.
    tcmd(tools,env,'ntfscp',img,payload,'/'+p.NAME)
    # Re-open actual image, re-census and compare identity after native write.
    x=p.Image(img.read_bytes());req(x.layout()==enrollment and x.ledger()==payload.read_bytes(),'native re-open identity and header')
    cfg=dict(layout=enrollment,nonce=nonce,header_sha=p.sha(h),device_identity='independent-lab-enrollment')
    pol=dict(mode='linux-opt-in',exclusive_device=True,no_foreign_writers=True,vfs_reserved=True,device_identity=cfg['device_identity'],fault_unit=P)
    req(p.admit(x,cfg,pol)=='ADMIT_CONDITIONAL','conditional admission')
    return img,x,cfg,pol
def tool_oracle(img,x,tools,env):
    name='/'+p.NAME;info=tcmd(tools,env,'ntfsinfo','-t','-F',name,img).decode()
    req('Dumping Inode 64' in info and 'MFT Record Seq. Numb.:\t 1' in info and 'Number of Hard Links:\t 1' in info and 'IN_USE' in info,'native FILE identity')
    req(all(re.search(k+r':\s*12288 \(0x3000\)(?: bytes)?',info,re.I) for k in ('Data size','Allocated size','Initialized size')),'native nonresident sizes')
    rows=tcmd(tools,env,'ntfsls','-a','-i','-l','-p','/',img).decode()
    req(re.search(r'^\s*64\s+12288\s+.*'+p.NAME+r'$',rows,re.M),'native root lookup')
    clusters=x.layout()['clusters'];runs=tcmd(tools,env,'ntfscluster','-F',name,img).decode()
    req(re.search(r'^\s*0\s+'+str(clusters[0])+r'\s+3\s*$',runs,re.M),'independent runlist')
    owners=tcmd(tools,env,'ntfscluster','-c',f'{clusters[0]}-{clusters[-1]}',img).decode()
    req(re.search(r'Inode 64 /'+p.NAME+r'/\$DATA',owners) and 'one inode found' in owners,'native owner search')
    req(tcmd(tools,env,'ntfscat',img,name)==x.ledger(),'independent full extent bytes')
    req(tcmd(tools,env,'ntfscat','-a','0xb0','-i','0',img)==x.mbits,'native MFT bitmap bytes')
    req(tcmd(tools,env,'ntfscat','-a','0x80','-i','6',img)==x.vbits,'native volume bitmap bytes')
    vinfo=tcmd(tools,env,'ntfsinfo','-m',img).decode()
    req('Volume Flags: 0x0000' in vinfo and 'No restart page' in vinfo,'native clean / blank log')
    req(all((65,0x80,'AltProof',p.one(x.records[65][1],0x80,'AltProof')['id']) in x.owned.values() for _ in (0,)),'ADS actually included')
    return dict(cluster=P,record=R,sector=B,volume_clusters=x.size,mft_initialized_records=x.nrec,allocated_records=len(x.records),all_owned_clusters=len(x.owned),
                allocated_bitmap_clusters=sum(p.bit(x.vbits,i) for i in range(x.size)),ledger_identity=[64,1],ledger_clusters=clusters,ledger_bytes=3*P,oracle_raw_ledger_and_bitmaps=True,native_single_owner=True,
                clean_blank_log=True,native_permissive_dacl=('S-1-1-0' in info and 'access:0x1f01ff' in info),ads_scanned=True)
def negatives(x,cfg,pol):
    result={};baseline=x.raw
    def reject(name,change,want_layout=False):
        a=bytearray(baseline);change(a)
        try:
            y=p.Image(a);layout=y.layout()
            if want_layout:req(layout!=cfg['layout'],'relocation must be otherwise valid')
            state=p.admit(y,cfg,pol)
            req(state=='REFUSE','unsafe accepted '+name);reason='admission refused'
        except (ValueError,struct.error,UnicodeError,IndexError) as e:
            # Never mistake an assertion triggered by unexpected admission
            # for a passing rejection.
            req(not str(e).startswith(('unsafe accepted','relocation must')),'negative oracle failure: '+str(e))
            req(not want_layout,'relocation must pass independent ownership census: '+str(e));reason=str(e)
        result[name]=reason
    ledger=p.one(x.records[64][1],0x80);clusters=x.layout()['clusters'];c0=clusters[0]
    def remap(a,img,i,name,lcn):
        at,n=p.one(img.records[i][1],0x80,name)['fields'][0]
        mutrec(a,img,i,lambda f:f.__setitem__(slice(at,at+n),lcn.to_bytes(n,'little',signed=True)))
    reject('other_unnamed_alias',lambda a:remap(a,x,65,'',c0))
    reject('other_named_ADS_alias',lambda a:remap(a,x,65,'AltProof',c0))
    bv=x.map(x.va,0);bm=x.map(x.mb,0)
    reject('ledger_cluster_unallocated',lambda a:setbit(a,bv,c0,False))
    free=next(i for i in range(9000,12000) if not p.bit(x.vbits,i))
    reject('unowned_allocated_cluster',lambda a:setbit(a,bv,free,True))
    reject('MFT_bitmap_FILE_mismatch',lambda a:setbit(a,bm,64,False))
    reject('stale_FILE_sequence',lambda a:mutrec(a,x,64,lambda f:p.p(f,16,'H',2)))
    reject('ledger_two_hardlinks',lambda a:mutrec(a,x,64,lambda f:p.p(f,18,'H',2)))
    reject('ledger_short_initialized_size',lambda a:mutrec(a,x,64,lambda f:p.p(f,ledger['x']+56,'Q',2*P)))
    reject('ledger_sparse_flag',lambda a:mutrec(a,x,64,lambda f:p.p(f,ledger['x']+12,'H',0x8000)))
    sd=p.one(x.records[64][1],0x50)
    reject('unhandled_attribute_list',lambda a:mutrec(a,x,64,lambda f:p.p(f,sd['x'],'I',0x20)))
    entries,ix,page=x.root_entries();off=x.map(ix,0);at=next(t for r,c,t in entries if r[2]==p.NAME)
    def wrong_root(a):
        q=bytearray(page);p.p(q,at,'Q',(1<<48)|65);a[off:off+P]=p.protect(q)
    reject('root_entry_wrong_FILE',wrong_root)
    reject('root_leaf_USA',lambda a:a.__setitem__(off+510,a[off+510]^128))
    reject('ledger_FILE_USA',lambda a:a.__setitem__(x.file_offset(64)+510,a[x.file_offset(64)+510]^128))
    reject('ledger_header_checksum',lambda a:a.__setitem__(c0*P+80,a[c0*P+80]^128))
    vi=p.one(x.records[3][1],0x70)
    def dirty(a):mutrec(a,x,3,lambda f:p.p(f,vi['vo']+10,'H',1))
    reject('dirty_volume',dirty)
    log=p.one(x.records[2][1],0x80);logoff=x.map(log,0)
    reject('nonblank_native_log_even_clean',lambda a:a.__setitem__(logoff,0))
    stale=l.slot(cfg['header_sha'],0,l.ZERO,l.blob(b'HOME',cfg['header_sha'],0),l.anchor(cfg['header_sha'],0))
    reject('nonempty_valid_slot_on_blank_log',lambda a:a.__setitem__(slice(clusters[1]*P,(clusters[1]+1)*P),stale))
    def foreign_serial(a):
        for off in (0,len(a)-B):p.p(a,off+72,'Q',x.serial^1)
    reject('foreign_volume_serial',foreign_serial)
    # A legitimate changed physical mapping can have no aliases and exact
    # allocated bits, yet it is not the enrolled extent and must be denied.
    dst=next(i for i in range(9000,12000) if not any(p.bit(x.vbits,j) for j in range(i,i+3)))
    def relocated(a):
        remap(a,x,64,'',dst)
        for i,c in enumerate(clusters):
            setbit(a,bv,c,False);setbit(a,bv,dst+i,True);a[(dst+i)*P:(dst+i+1)*P]=baseline[c*P:(c+1)*P]
    reject('valid_relocated_extent_stale_enrollment',relocated,True)
    # Mount admission must not mistake allocation identity for writer exclusion.
    for k,v in [('mode','windows-native'),('exclusive_device',False),('no_foreign_writers',False),('vfs_reserved',False),('device_identity','cloned-different-device'),('fault_unit',8192)]:
        req(p.admit(x,cfg,pol|{k:v})=='REFUSE','policy gate '+k);result['policy_'+k]='refused'
    # A correct-looking valid new header is not the enrolled nonce/config.
    def stale_nonce(a):a[c0*P:(c0+1)*P]=p.header(cfg['layout'],bytes(32))
    reject('stale_valid_header_nonce',stale_nonce)
    return result
def lock_probe(d):
    # Only a separate synthetic one-byte regular file, never the NTFS device.
    f=d/'advisory-only';f.write_bytes(b'A')
    with f.open('r+b') as a:
        fcntl.flock(a,fcntl.LOCK_EX|fcntl.LOCK_NB)
        script="import fcntl,sys; f=open(sys.argv[1],'r+b');\ntry: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\nexcept BlockingIOError: sys.exit(33)\nsys.exit(1)"
        req(subprocess.run([sys.executable,'-c',script,str(f)]).returncode==33,'cooperative lock must refuse')
        # A non-cooperating regular-file writer is still possible.
        req(subprocess.run([sys.executable,'-c',"import sys; f=open(sys.argv[1],'r+b');f.write(b'B');f.close()",str(f)]).returncode==0,'uncooperative writer demonstration')
        a.seek(0);req(a.read()==b'B','advisory lock not exclusion')
    return dict(cooperative_lock_denied=True,uncooperative_write_possible=True)
def model(binding):
    kinds=['OLD','REPAIR','CHECKPOINT_PENDING','REUSE_READY','REFUSE'];e=[];prior=l.ZERO
    active=l.slot(binding,0,prior,l.blob(b'HOME',binding,0),l.anchor(binding,0))
    for g in range(3):
        q=l.build(binding,g,prior,active);cert=l.certificate(q);out={k:[0]*len(kinds) for k in ('tail','home_slot','root_a','root_b','receipt')}
        def check(stage,m,want,c=cert):
            got=l.classify(q,m,c);req(got==want,stage+' '+str((got,want)));out[stage][kinds.index(got)]+=1
            if got!='REUSE_READY':req(not l.ready_for_next(q,m,c),'premature reuse')
        # Independent exact-state oracle: based on actual equality categories,
        # not wire parsing, digest, classify or synthetic certificate builder.
        t=[l.cut(q.tail0,q.tail1,i) for i in range(256)]
        h=[l.cut(q.home0,q.home1,i) for i in range(256)]
        s=[l.cut(q.prior,q.nextslot,i) for i in range(256)]
        ra=[l.cut(q.ra0,q.ra1,i) for i in range(256)];rb=[l.cut(q.rb0,q.rb1,i) for i in range(256)]
        for a in t:check('tail',l.medium(q,q.home0,a,q.prior,q.ra0,q.rb0),'REPAIR' if a==q.tail1 else 'OLD')
        # Deduplicate only byte-identical combinations; count all masks.
        memo={}
        for home in h:
            for slot in s:
                key=(home,slot)
                want='CHECKPOINT_PENDING' if home==q.home1 and slot==q.nextslot else 'REPAIR'
                if key not in memo:
                    m=l.medium(q,home,q.tail1,slot,q.ra0,q.rb0);got=l.classify(q,m,cert)
                    req(got==want and not l.ready_for_next(q,m,cert),'home+slot cut / reuse');memo[key]=got
                    # Every possible set of durability/error bits, independent
                    # exact-state oracle. Count masks separately below.
                    for bits in range(128):req(l.ack(q,m,bits)==(want=='CHECKPOINT_PENDING' and bits==63),'receipt false ack')
                out['home_slot'][kinds.index(memo[key])]+=1
        for iris in ra:check('root_a',l.medium(q,q.home1,q.tail1,q.nextslot,iris,q.rb0),'CHECKPOINT_PENDING')
        for iris in rb:check('root_b',l.medium(q,q.home1,q.tail1,q.nextslot,q.ra1,iris),'REUSE_READY' if iris==q.rb1 else 'CHECKPOINT_PENDING')
        # Explicit FIFO root ordering and predecessor preservation fail-closed.
        stable=l.medium(q,q.home1,q.tail1,q.nextslot,q.ra1,q.rb1)
        req(l.ready_for_next(q,stable,cert) and not l.ready_for_next(q,stable,None) and not l.ready_for_next(q,stable,bytes(32)),'actual provider proof prerequisite')
        bad=[]
        def refusal(name,m,c=cert):
            req(l.classify(q,m,c)=='REFUSE' and not l.ready_for_next(q,m,c),'expected refusal '+name);bad.append(name)
        refusal('root_before_home',l.medium(q,q.home0,q.tail1,q.nextslot,q.ra1,q.rb0))
        refusal('wrong_root_copy_identity',l.medium(q,q.home1,q.tail1,q.nextslot,q.ra1,q.ra1))
        refusal('root_b_before_a',l.medium(q,q.home1,q.tail1,q.nextslot,q.ra0,q.rb1))
        refusal('new_slot_before_native_decision',l.medium(q,q.home0,q.tail0,q.nextslot,q.ra0,q.rb0))
        refusal('stale_valid_wrong_parent_slot',l.medium(q,q.home0,q.tail1,l.slot(binding,max(0,g-1),l.ZERO,q.home1,q.ra1+q.rb1),q.ra0,q.rb0))
        refusal('future_foreign_slot',l.medium(q,q.home0,q.tail1,l.slot(binding,g+3,active,q.home1,q.ra1+q.rb1),q.ra0,q.rb0))
        refusal('foreign_volume_valid_slot',l.medium(q,q.home0,q.tail1,l.slot(bytes(32),g+1,active,q.home1,q.ra1+q.rb1),q.ra0,q.rb0))
        # Reusing active slot early destroys the sole predecessor proof.
        m=l.medium(q,q.home0,q.tail1,q.nextslot,q.ra0,q.rb0)
        refusal('active_slot_overwritten',(l.Medium(q.nextslot,m.b,m.home,m.tail,m.r0,m.r1) if g%2==0 else l.Medium(m.a,q.nextslot,m.home,m.tail,m.r0,m.r1)))
        foreign=bytearray(q.home1);foreign[780]^=1
        refusal('unreconstructable_home_byte',l.medium(q,bytes(foreign),q.tail1,q.nextslot,q.ra0,q.rb0))
        refusal('checkpoint_without_provider',stable,None)
        # A checksum-invalid inactive slot is a replaceable destination only
        # while independently qualified predecessor/native decision and HOME
        # authority survive. It is not a new authority.
        garble=bytearray(q.nextslot);garble[1000]^=1
        m=l.medium(q,q.home0,q.tail1,bytes(garble),q.ra0,q.rb0)
        req(l.classify(q,m,cert)=='REPAIR' and not l.ready_for_next(q,m,cert) and not l.ack(q,m,63),'invalid inactive slot is not authority')
        # For each ordered root-B cut, both complete root hashes and independent
        # certificate are required before permitting next generation's reuse.
        ack_masks=out['home_slot'][kinds.index('CHECKPOINT_PENDING')]
        req(ack_masks>0 and out['tail'][-1]==out['home_slot'][-1]==out['root_a'][-1]==out['root_b'][-1]==0,'ordered cut refusal')
        e.append(dict(generation=g+1,active_slot=g%2,next_slot=1-g%2,cuts={k:v for k,v in out.items() if k!='receipt'},receipt_mask_combinations=65536*128,unique_receipt_states=len(memo)*128,qualifying_ack_mask_combinations=ack_masks,false_ack=0,negative=bad,invalid_inactive_repair_no_ack=True,retirement_recomputed=True))
        # Advance only from a proved stable/retired context. Prior remains
        # physically present; next cycle overwrites it only in phase 2.
        prior,active=q.active,q.nextslot
    return dict(labels=kinds,cycles=e,speculative_opaque_root_provider=True,no_native_checkpoint_execution=True)
def main():
    q=argparse.ArgumentParser();q.add_argument('--tools',type=Path,required=True);q.add_argument('--lib',type=Path,required=True);a=q.parse_args()
    tools=a.tools.resolve();env=os.environ.copy();env['LD_LIBRARY_PATH']=str(a.lib.resolve())
    version=tcmd(tools,env,'mkntfs','--version').decode();req('2026.11.30' in version,'pinned test tool version')
    with tempfile.TemporaryDirectory() as td:
        d=Path(td);img,x,cfg,pol=setup(d,tools,env);placement=tool_oracle(img,x,tools,env);bad=negatives(x,cfg,pol);lock=lock_probe(d);proof=model(cfg['header_sha'])
    print(json.dumps(dict(qualified=True,scope='actual bounded allocated NTFS image and independent placement oracle; conditional abstract two-slot retirement, no actual native root producer or mount',placement=placement,negative_admission=bad,lock_probe=lock,lifecycle=proof),indent=2,sort_keys=True))
if __name__=='__main__':main()
