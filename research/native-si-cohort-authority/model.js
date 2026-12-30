// SPDX-License-Identifier: GPL-2.0-only
// Research-only codec/conditional restart model. Regular synthetic arrays only.
'use strict';
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const P=4096,B=512,F=1024, M=Buffer.from('RNTCA001');
const zero=Buffer.alloc(B),eq=(a,b)=>a.equals(b),sha=(...a)=>{const h=crypto.createHash('sha256');for(const b of a)h.update(b);return h.digest()};
const le16=(a,o)=>a.readUInt16LE(o), le32=(a,o)=>a.readUInt32LE(o), le64=(a,o)=>Number(a.readBigUInt64LE(o));
const put16=(a,o,v)=>a.writeUInt16LE(v,o),put32=(a,o,v)=>a.writeUInt32LE(v,o),put64=(a,o,v)=>a.writeBigUInt64LE(BigInt(v),o);
function requireThat(v,m){if(!v)throw new Error(m)}
function read(dir,n,size){const f=path.join(dir,n), m=fs.lstatSync(f);requireThat(m.isFile()&&m.size===size,'synthetic regular file/length');return fs.readFileSync(f)}
function write(dir,n,b){fs.writeFileSync(path.join(dir,n),b,{flag:'wx'})}
function fixed(raw,magic){
 const x=Buffer.from(raw), off=le16(raw,4), n=le16(raw,6),tag=le16(raw,off);
 requireThat(raw.subarray(0,4).toString()===magic&&off>=8&&off+2*n<=510&&n===raw.length/B+1&&tag>0&&tag<65535,'USA header');
 for(let i=1;i<n;i++){const t=i*B-2;requireThat(le16(raw,t)===tag,'USA trailer');put16(x,t,le16(raw,off+2*i))}
 return x
}
function protect(fx,tag){const x=Buffer.from(fx),off=le16(x,4),n=le16(x,6);requireThat(off>=8&&off+2*n<=510&&n===x.length/B+1&&tag>0&&tag<65535,'USA encode');put16(x,off,tag);for(let i=1;i<n;i++){const t=i*B-2;put16(x,off+2*i,le16(fx,t));put16(x,t,tag)}return x}
function validTail(x){try{return fixed(x,'RCRD')}catch(e){return null}}
function ctx(dir){const boot=read(dir,'boot.bin',512), mft=read(dir,'mft.bin',4096), history=read(dir,'history.bin',0x4c4000-8192);
 requireThat(boot.subarray(3,11).toString()==='NTFS    '&&le16(boot,11)===512&&boot[13]===8&&boot.readInt8(64)===-10&&le64(boot,48)===85845,'known boot profile');
 // All retained roots and ring bytes except alternating tails. An intentionally
 // expensive bound for this proof; not a hot-path proposal.
 return {volume:sha(Buffer.from('ROADNTFS-CA-VOL-v1\0'),boot,mft),history:sha(Buffer.from('ROADNTFS-CA-HISTORY-v1\0'),history)}
}
function fileProfile(page){
 requireThat(page.length===P&&eq(page.subarray(3072),Buffer.alloc(F)),'unallocated slot');
 for(let i=0;i<3;i++){const r=page.subarray(i*F,(i+1)*F), x=fixed(r,'FILE');
  requireThat(le16(r,4)===48&&le16(r,6)===3&&le32(x,44)===36+i&&le16(x,16)===1,'cohort FILE identity');
  if(i===2)requireThat(le16(x,18)===1&&le16(x,20)===56&&le32(x,56)===16&&le32(x,60)===96&&x[64]===0&&le32(x,72)===72&&le16(x,76)===24,'bounded SI layout')
 }
}
function encodeAuthority(c,home,active,inactive,gen,slot,activeSlot){
 fileProfile(home);
 const a=Buffer.alloc(B);M.copy(a);put32(a,8,1);put32(a,12,B);put64(a,16,gen);put32(a,24,slot);put32(a,28,activeSlot);
 [P,F,B,36,38,1].forEach((v,i)=>put32(a,32+4*i,v));put64(a,56,9);put64(a,64,85854);
 put64(a,72,le64(fixed(active,'RCRD'),32));put64(a,80,le64(home,2*F+8));
 for(let i=0;i<3;i++)home.copy(a,88+i*6,i*F+48,i*F+54);
 c.volume.copy(a,112);c.history.copy(a,144);sha(active).copy(a,176);sha(inactive).copy(a,208);sha(home).copy(a,240);
 sha(a.subarray(0,480)).copy(a,480);return a
}
function decodeAuthority(raw,c,active,gen,slot,activeSlot){
 requireThat(raw.length===B&&eq(raw.subarray(0,8),M)&&eq(sha(raw.subarray(0,480)),raw.subarray(480)),'authority checksum/header');
 requireThat(le32(raw,8)===1&&le32(raw,12)===B&&le64(raw,16)===gen&&le32(raw,24)===slot&&le32(raw,28)===activeSlot,'authority generation/slot');
 [P,F,B,36,38,1].forEach((v,i)=>requireThat(le32(raw,32+4*i)===v,'identity/profile'));
 requireThat(le64(raw,56)===9&&le64(raw,64)===85854,'physical mapping');
 requireThat(eq(raw.subarray(106,112),Buffer.alloc(6))&&eq(raw.subarray(272,480),Buffer.alloc(208)),'reserved');
 requireThat(eq(raw.subarray(112,144),c.volume)&&eq(raw.subarray(144,176),c.history)&&eq(raw.subarray(176,208),sha(active))&&le64(raw,72)===le64(fixed(active,'RCRD'),32),'active/root/volume authority');
 for(let i=0;i<3;i++)requireThat(le16(raw,88+i*6)>0&&le16(raw,88+i*6)<65534,'old USA range');
 return raw
}
function decodeDecision(active,candidate){
 const old=fixed(active,'RCRD'), z=fixed(candidate,'RCRD'),off=le16(old,24),epoch=Math.floor(le64(old,32)/2**20);
 requireThat(le64(old,32)===0x20352d&&off===2568&&le64(old,8)===26*P,'observed predecessor');
 const lsn=epoch*2**20+(26*P+off)/8, termOff=off+216,term=epoch*2**20+(26*P+termOff)/8,end=termOff+88;
 function envelope(at,ls,pv,fl,sz){
  requireThat(le64(z,at)===ls&&le64(z,at+8)===pv&&le64(z,at+16)===0&&le32(z,at+24)===sz&&le32(z,at+28)===0&&le32(z,at+32)===1&&le32(z,at+36)===24&&le16(z,at+40)===fl&&eq(z.subarray(at+42,at+48),Buffer.alloc(6)),'native record envelope')
 }
 envelope(off,lsn,0,0,168);envelope(termOff,term,lsn,2,40);
 const action=z.subarray(off+48,termOff),forget=z.subarray(termOff+48,end);
 [7,7,40,63,104,63,24,1,56,33,4,2].forEach((v,i)=>requireThat(le16(action,2*i)===v,'native SI action'));
 requireThat(le64(action,24)===9&&le64(action,32)===85854&&action[103]===0&&action[167]===0,'native SI mapping/padding');
 [27,1,40,0,40,0,24,0,0,0,0,2].forEach((v,i)=>requireThat(le16(forget,2*i)===v,'native terminal'));
 requireThat(le64(forget,24)===0&&eq(forget.subarray(32),Buffer.alloc(8,255)),'native terminal payload');
 // Only 15 bytes in the selected SI suffix can differ (low bytes preserved).
 const redo=action.subarray(40,103),undo=action.subarray(104,167);
 requireThat(redo[7]===undo[7]&&eq(redo.subarray(15),undo.subarray(15))&&!eq(redo,undo),'bounded SI suffix');
 const hi=(b,o)=>Buffer.concat([Buffer.from([0]),b.subarray(o,o+7)]).readBigUInt64LE(0);
 const delta=hi(redo,0)-hi(undo,0);requireThat(delta>0n&&delta===hi(redo,8)-hi(undo,8),'equal positive timestamp delta');
 const a=Buffer.from(old);a.fill(0,off);z.copy(a,off,off,end);put16(a,24,end);put64(a,32,term);
 const tag=le16(candidate,40);
 requireThat(tag===0x6bf8&&tag!==le16(active,40)&&eq(protect(a,tag),candidate),'complete exact bounded tail');
 return {redo,undo,lsn,term}
}
// Recover full old raw cohort using ONLY observed home, durable authority and
// native undo. Every underived byte is preserved then checked against digest.
function reconstruct(a,d,home){
 const old=Buffer.from(home);
 for(let i=0;i<3;i++){a.copy(old,i*F+48,88+6*i,94+6*i);const tag=le16(a,88+6*i);put16(old,i*F+510,tag);put16(old,i*F+1022,tag)}
 put64(old,2*F+8,le64(a,80));d.undo.copy(old,2*F+89);
 requireThat(eq(sha(old),a.subarray(240,272)),'full OLD digest');
 fileProfile(old);
 const next=Buffer.from(old);
 for(let i=0;i<3;i++){
  const r=fixed(old.subarray(i*F,(i+1)*F),'FILE');
  if(i===2){d.redo.copy(r,89);put64(r,8,d.lsn)}
  protect(r,le16(r,48)+1).copy(next,i*F)
 }
 fileProfile(next);
 for(let i=0;i<8;i++){const s=i*B,e=s+B,b=home.subarray(s,e);requireThat(eq(b,old.subarray(s,e))||eq(b,next.subarray(s,e)),'non-whole-sector family')}
 return {old,next}
}
// Restart entry point. No trusted full OLD or NEW arrays are arguments.
function recover(c,authority,alternate,active,candidate,home){
 try{
  const a=decodeAuthority(authority,c,active,1,0,2);
  if(eq(sha(candidate),a.subarray(208,240))||!validTail(candidate)){
   requireThat(eq(sha(home),a.subarray(240,272))&&eq(alternate,zero),'predecision dependency');
   fileProfile(home);return {state:'OLD',home}
  }
  const d=decodeDecision(active,candidate), {next}=reconstruct(a,d,home);
  const an=encodeAuthority(c,next,candidate,active,2,1,3);
  // A complete but foreign/stale alternate is unsafe. A checksum-invalid
  // alternate is also refused unless it is the initial all-zero slot; this
  // model guarantees only whole 512B authority sector transitions.
  requireThat(eq(alternate,zero)||eq(alternate,an),'alternate authority mismatch');
  return {state:eq(home,next)&&eq(alternate,an)?'NEW':'REPAIR',home:next,authority:an}
 }catch(e){return {state:'REFUSE'}}
}
function cut(a,b,m){const x=Buffer.from(a);for(let i=0;i<8;i++)if(m&(1<<i))b.copy(x,i*B,i*B,(i+1)*B);return x}
function ack(result,r){return result.state==='NEW'&&r.tail&&r.home&&r.authority&&r.finalFence&&r.readback&&r.data&&!r.error}
function receipt(mask){return {tail:!!(mask&1),home:!!(mask&2),authority:!!(mask&4),finalFence:!!(mask&8),readback:!!(mask&16),data:!!(mask&32),error:!!(mask&64)}}
function test(dir){
 const c=ctx(dir),active=read(dir,'active.bin',P),inactive=read(dir,'inactive.bin',P),old=read(dir,'old-home.bin',P),next=read(dir,'new-home.bin',P),newtail=read(dir,'new-tail.bin',P);
 const ao=encodeAuthority(c,old,active,inactive,1,0,2),an=encodeAuthority(c,next,newtail,active,2,1,3);
 requireThat(eq(ao,read(dir,'old-expected.auth',B))&&eq(an,read(dir,'new-expected.auth',B)),'independent authority codec byte equality');
 const cuts=[], homes=[], labels=['OLD','REPAIR','NEW','REFUSE'],counts=[0,0,0,0],ordered=[0,0,0,0],repeat=[0,0,0,0];
 for(let i=0;i<256;i++){cuts.push(cut(inactive,newtail,i));homes.push(cut(old,next,i))}
 const identities=a=>{const m=new Map();return a.map(b=>{const k=b.toString('hex');if(!m.has(k))m.set(k,m.size);return m.get(k)})};
 const tailIds=identities(cuts),homeIds=identities(homes),memo=new Map(),doRecovery=(ti,hi,k)=>{
  // Deduplicate only byte-identical tail/home arrays; mask multiplicities
  // remain fully counted. No digest-based shortcut for deciding equality.
  const key=tailIds[ti]+'/'+homeIds[hi]+'/'+k;
  if(!memo.has(key)){const r=recover(c,ao,k?an:zero,active,cuts[ti],homes[hi]);if(r.state==='OLD')requireThat(eq(r.home,old),'exact OLD');if(r.state==='NEW'||r.state==='REPAIR')requireThat(eq(r.home,next)&&eq(r.authority,an),'exact rebuilt postimage');memo.set(key,labels.indexOf(r.state))}
  return memo.get(key)
 };
 for(let i=0;i<256;i++)for(let j=0;j<256;j++)for(let k=0;k<2;k++)counts[doRecovery(i,j,k)]++;
 // Ordered protocol: predecessor durable, phase-1 tail only (256 masks),
 // then phase-2 HOME + new authority (512 masks). Duplicate boundary counts.
 for(let i=0;i<256;i++)ordered[doRecovery(i,0,0)]++;
 const final=[];for(let j=0;j<256;j++)for(let k=0;k<2;k++){const r=doRecovery(255,j,k);ordered[r]++;final[2*j+k]=r}
 for(let i=0;i<512;i++)for(let j=0;j<512;j++){const h=(i>>1)|(j>>1),k=(i|j)&1;repeat[final[2*h+k]]++}
 requireThat(ordered[3]===0&&repeat[3]===0,'permitted cut recovery refused');
 // ACK is separate from reconstructing a successful persisted decision.
 let ackCount=0,early=0;for(let j=0;j<512;j++)for(let m=0;m<128;m++){const ok=ack({state:labels[final[j]]},receipt(m));if(ok){ackCount++;if(m!==63||final[j]!==2)early++}}
 requireThat(early===0,'false ack');let negatives={home:0,old_authority:0,alternate:0};
 for(let i=0;i<P;i++){const b=Buffer.from(next);b[i]^=128;const r=recover(c,ao,an,active,newtail,b);if(r.state==='REFUSE')negatives.home++;else throw new Error('out-of-family home corruption accepted')}
 for(let i=0;i<B;i++){const b=Buffer.from(ao);b[i]^=128;if(recover(c,b,an,active,newtail,next).state==='REFUSE')negatives.old_authority++;else throw new Error('old authority corruption accepted')}
 for(let i=0;i<B;i++){const b=Buffer.from(an);b[i]^=128;if(recover(c,ao,b,active,newtail,next).state==='REFUSE')negatives.alternate++;else throw new Error('foreign alternate accepted')}
 const named=[];
 function reject(name,cc,aa,bb,ac,t,h){requireThat(recover(cc,aa,bb,ac,t,h).state==='REFUSE',name);named.push(name)}
 reject('missing_old_authority',c,zero,an,active,newtail,next);
 let ac=Buffer.from(active);ac[300]^=128;reject('prior_tail_changed',c,ao,an,ac,newtail,next);
 let hc=Buffer.from(c.history);hc[0]^=128;reject('retained_roots_or_history_changed',{...c,history:hc},ao,an,active,newtail,next);
 let vc=Buffer.from(c.volume);vc[0]^=128;reject('volume_or_mapping_changed',{...c,volume:vc},ao,an,active,newtail,next);
 let stale=Buffer.from(ao);put64(stale,16,0);sha(stale.subarray(0,480)).copy(stale,480);reject('stale_valid_checksum_generation',c,stale,an,active,newtail,next);
 let wrong=Buffer.from(an);wrong[240]^=128;sha(wrong.subarray(0,480)).copy(wrong,480);reject('foreign_valid_checksum_alternate',c,ao,wrong,active,newtail,next);
 let wrongOld=Buffer.from(ao);wrongOld[240]^=128;sha(wrongOld.subarray(0,480)).copy(wrongOld,480);reject('foreign_valid_checksum_old_cohort',c,wrongOld,zero,active,newtail,old);
 reject('new_authority_before_tail',c,ao,an,active,inactive,old);
 const alternateHome=Buffer.from(old);alternateHome[700]^=1;fileProfile(alternateHome);reject('different_valid_FILE_cohort_same_native_action',c,ao,zero,active,newtail,alternateHome);
 const invalid=Buffer.from(fixed(newtail,'RCRD'));invalid[2568+48]^=1;reject('valid_USA_wrong_action',c,ao,zero,active,protect(invalid,0x6bf8),old);
 // New authority is a stable successor anchor (no claim of generalized next
 // append or permission to retire old slot).
 decodeAuthority(an,c,newtail,2,1,3);requireThat(eq(an.subarray(208,240),sha(active))&&eq(an.subarray(240,272),sha(next)),'successor stable anchor');
 return {counts,ordered,repeat,ackCount,early,negatives,named,oldAuthority:sha(ao).toString('hex'),newAuthority:sha(an).toString('hex'),successorAnchor:true}
}
const [mode,dir,out]=process.argv.slice(2);
if(mode==='test')console.log(JSON.stringify(test(dir)));
else if(mode==='recover'){
 const c=ctx(dir),r=recover(c,read(dir,'old.auth',B),read(dir,'alternate.auth',B),read(dir,'active.bin',P),read(dir,'candidate.bin',P),read(dir,'home.bin',P));
 if(r.home)write(out,'home.bin',r.home);if(r.authority)write(out,'next.auth',r.authority);console.log(JSON.stringify({state:r.state}));
}else throw new Error('test or recover, synthetic input directory only');
