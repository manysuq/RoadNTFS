#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary one-target synchronous ownership + fixed generic DATA with genuine native times."""
from pathlib import Path
import tempfile,sys,struct,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'compact-joint-prepared'))
import prepared as p
R=p.R;rg=p.rg;l=p.l;B=p.B
MAGIC=(b'RNJTMF01',b'RNJTHD01',b'RNJTCK01')
def wire(cookie,kind,*a,**kw):
 raw=bytearray(l.wire(cookie,kind,*a,**kw));raw[:8]=MAGIC[kind];struct.pack_into('<I',raw,B-4,rg.typed.crc(raw[:-4]));return raw
def gen(t,split,v,res):
 f=l.generate(t,split,v,res)
 with f['image'].open('r+b')as fp:
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.flush();os.fsync(fp.fileno())
 return f
def setup(src,f):
 p.setup(src,f);q=src/'vfs.c';s=R(q.read_text(),'    u64 jf_layout,jf_checkpoint_layout;', '    u64 jf_now_ticks,jf_home_ticks;\n    u64 jf_layout,jf_checkpoint_layout;');q.write_text(s)
 q=src/'times_write.rs';s=R(q.read_text(),'fn si_location(record:', 'pub(crate) fn si_location(record:');q.write_text(s)
 q=src/'guest_swap_rust.rs';q.write_bytes(q.read_bytes()+b'\n'+(D/'projection.rs').read_bytes())
 q=src/'session_wire.h';s=q.read_text()
 for a,b in zip(l.MAGIC,MAGIC):
  assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 s=R(s,'u64 serial,gen,base_epoch,base_serial,layout,base_layout;','u64 serial,gen,base_epoch,base_serial,layout,base_layout,ticks,prev_ticks,base_ticks;')
 s=R(s,'    put_unaligned_le64(r->layout,p+1648);','    put_unaligned_le64(r->ticks,p+1664);put_unaligned_le64(r->layout,p+1648);')
 s=R(s,'        put_unaligned_le64(r->base_layout,p+1656);','        put_unaligned_le64(r->base_layout,p+1656);put_unaligned_le64(r->prev_ticks,p+1672);put_unaligned_le64(r->base_ticks,p+1680);')
 s=R(s,'    if(hi->layout<lo->layout', '    if((!head&&hi->prev_ticks!=lo->ticks)||(hi->gen==lo->gen&&lo->ticks!=hi->ticks))return false;\n    if(hi->layout<lo->layout')
 s=R(s,'    r->layout=get_unaligned_le64(p+1648);','    r->ticks=get_unaligned_le64(p+1664);if((!r->ticks)!=(!r->gen)||r->ticks>S64_MAX)return -EUCLEAN;\n    r->layout=get_unaligned_le64(p+1648);')
 s=R(s,'        r->base_layout=get_unaligned_le64(p+1656);','''        r->base_layout=get_unaligned_le64(p+1656);r->prev_ticks=get_unaligned_le64(p+1672);r->base_ticks=get_unaligned_le64(p+1680);
        if((!r->base_ticks)!=(!r->base_epoch)||(!r->prev_ticks)!=(r->gen<2)||
           r->base_ticks>S64_MAX||r->prev_ticks>S64_MAX||
           (r->gen&&r->base_epoch+1==r->gen&&r->prev_ticks!=r->base_ticks))return -EUCLEAN;''')
 q.write_text(s)
 q=src/'super_kernel.h';s=q.read_text();i=s.index('    return rntfs_range_expected');j=s.index('\n}',i);s=s[:i]+s[i:j].replace('return rntfs_range_expected','int rc=rntfs_range_expected')+'\n    return rc?rc:jct_apply(mnt,mnt->sc_epoch,mnt->jf_home_ticks,w->sc_home,w->raw_plan);'+s[j:]
 s=R(s,'c->layout=m->jf_layout;', 'c->layout=m->jf_layout;c->ticks=m->jf_now_ticks;');s=s.replace('m->jf_checkpoint_layout=c->layout;', 'm->jf_checkpoint_layout=c->layout;m->jf_home_ticks=c->ticks;');assert s.count('m->jf_home_ticks=c->ticks;')==2
 s=R(s,'    if(c->layout!=','    if(c->ticks!=(c->gen==d->gen?d->ticks:d->base_ticks))return -EUCLEAN;\n    if(c->layout!=');q.write_text(s)
 q=src/'session_state.h';s=q.read_text().replace('h->layout=mnt->jf_layout;', 'h->layout=mnt->jf_layout;h->ticks=mnt->jf_now_ticks;');assert s.count('h->ticks=mnt->jf_now_ticks;')==2
 s=R(s,'    d->base_layout=mnt->jf_checkpoint_layout;', '    if(!w->want_ticks)return -EUCLEAN;d->prev_ticks=mnt->jf_now_ticks;d->ticks=w->want_ticks;d->base_ticks=mnt->jf_home_ticks;\n    d->base_layout=mnt->jf_checkpoint_layout;')
 s=R(s,'mnt->jf_layout=d->layout;}','mnt->jf_layout=d->layout;mnt->jf_now_ticks=d->ticks;}')
 s=R(s,'    mnt->jf_layout=d->layout;', '    if(h->ticks!=d->ticks||c->ticks!=d->ticks){rc=-EUCLEAN;goto done;}mnt->jf_now_ticks=d->ticks;\n    mnt->jf_layout=d->layout;')
 s=R(s,'rc=jf_expected_at(mnt,w,d->layout-(d->gen&&!d->pages),d->layout);','rc=jf_expected_at(mnt,w,d->layout-(d->gen&&!d->pages),d->layout,d->gen?d->gen-1:0,d->gen,d->prev_ticks,d->ticks);')
 q.write_text(s)
 q=src/'guest_swap_kernel.h';s=q.read_text()
 s=R(s,'struct typed_work {','struct typed_work {\n    u64 want_ticks;')
 k='static int jf_expected_at(struct rntfs_sb *mnt,struct typed_work *w,u64 old_layout,u64 new_layout)';s=R(s,k,'''extern int rntfs_joint_content_file(const void*,u64,u16,u64,u64,const u64*,size_t,const u8*,u8*,u8*);
static int jct_apply(struct rntfs_sb *mnt,u64 gen,u64 ticks,u8 *group,u8 *decoded){
 return rntfs_joint_content_file(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,gen,ticks,swap_group_at,SWAP_GROUPS,swap_initial_groups,group,decoded);
}
static int jf_expected_at(struct rntfs_sb *mnt,struct typed_work *w,u64 old_layout,u64 new_layout,u64 old_e,u64 new_e,u64 old_ticks,u64 new_ticks)''')
 s=R(s,'w->prior,w->expected_old,w->decoded);\n    if(rc)return rc;','w->prior,w->expected_old,w->decoded);\n    if(!rc)rc=jct_apply(mnt,old_e,old_ticks,w->expected_old,w->decoded);if(rc)return rc;')
 s=R(s,'w->next,w->expected_new,w->decoded);\n    if(rc)return rc;','w->next,w->expected_new,w->decoded);\n    if(!rc)rc=jct_apply(mnt,new_e,new_ticks,w->expected_new,w->decoded);if(rc)return rc;')
 s=R(s,'return jf_expected_at(m,w,m->jf_layout,m->jf_layout+!!memcmp(w->prior,w->next,RMASK));','return jf_expected_at(m,w,m->jf_layout,m->jf_layout+!!memcmp(w->prior,w->next,RMASK),data_epoch,data_epoch+!!w->want_ticks,m->jf_now_ticks,w->want_ticks?w->want_ticks:m->jf_now_ticks);')
 s=R(s,'    if(epoch>=LIMIT_EPOCH){rc=-EOVERFLOW;goto out;}', '    if(tx->batch){rc=-EOPNOTSUPP;goto out;}rc=rntfs_ticks(current_time(inode),&w->want_ticks);if(rc||!w->want_ticks){if(!rc)rc=-EINVAL;goto out;}\n    if(epoch>=LIMIT_EPOCH){rc=-EOVERFLOW;goto out;}')
 s=R(s,' rc=expected(m,w,epoch);if(rc)goto out;rc=home_check',' rc=rntfs_ticks(current_time(inode),&w->want_ticks);if(rc||!w->want_ticks){if(!rc)rc=-EINVAL;goto out;}\n rc=expected(m,w,epoch);if(rc)goto out;rc=home_check')
 anchor=' for(i=0;i<n;i++){offset=rphys';i=s.index(anchor);j=s.index(' rc=fence(sb);',i)
 s=s[:j]+''' {unsigned int moved=0;for(i=0;i<SWAP_GROUPS;i++)if(memcmp(w->expected_old+i*B,w->expected_new+i*B,B)){
    rc=rntfs_write_disk_raw(sb,swap_group_at[i],w->expected_new+i*B,B);if(rc)goto out;moved++;}if(moved!=1){rc=-EUCLEAN;goto out;}}
'''+s[j:]
 i=s.index(' /* Only DATA changed.');j=s.index(' rc=home_check',i);s=s[:i]+' if(m->jf_layout!=m->jf_checkpoint_layout){rc=-EUCLEAN;goto out;}\n'+s[j:]
 s=R(s,'fixed_mft_pages=0','fixed_mft_pages=1')
 s=R(s,' io->ki_pos+=count;rc=count;', ' inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(m->jf_now_ticks));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(m->jf_now_ticks));\n io->ki_pos+=count;rc=count;')
 s=R(s,' io->ki_pos+=len;rc=len;', ' inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(m->jf_now_ticks));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(m->jf_now_ticks));\n io->ki_pos+=len;rc=len;')
 s=R(s,' if(!joint_auto||!(io->ki_flags&IOCB_DSYNC))',' if(!(io->ki_flags&IOCB_DSYNC)){rc=-EOPNOTSUPP;goto done;}\n if(!joint_auto||!(io->ki_flags&IOCB_DSYNC))')
 q.write_text(s)
if __name__=='__main__':
 v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES'])
 with tempfile.TemporaryDirectory(prefix='rntfs-normal-joint-clock-')as n:
  t=Path(n);f=gen(t,True,v,res[:64*B]);setup(t/'src',f);rg.base.build(t/'src',k);print('JOINT_SI_KO=PASS')
