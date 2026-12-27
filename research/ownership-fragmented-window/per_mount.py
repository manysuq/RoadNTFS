#!/usr/bin/env python3
"""Independent enrolled native FILEs and journal identities per mounted volume."""
from pathlib import Path
import tempfile,os
import composer as fw
rg=fw.rg;R=fw.R
def bind(s,fn,stmt):
 import re
 m=re.search(r'(?m)^static (?:int|u64|bool|void|ssize_t) '+fn+r'\(',s);assert m,fn
 i=m.start();j=s.index('{',i);return s[:j+1]+'\n '+stmt+'\n'+s[j+1:]
def mount_build(dst):
 fw.build(dst)
 p=dst/'swap_fixture.h';s=p.read_text();s=R(s,'static struct en_state en;','');s=s.replace('(en.','(enp->');p.write_text(s)
 p=dst/'vfs.c';s=p.read_text();s=R(s,'struct rntfs_sb {','struct rntfs_sb {\n    const struct en_state *profile; /* immutable throughout this mount */')
 s=R(s,'static bool swap_hidden(u64 n);','static bool swap_hidden(const struct en_state *,u64);')
 s=R(s,'!swap_hidden(selected)','!swap_hidden(mount->profile,selected)')
 s=R(s,'struct rntfs_emit_context { struct dir_context *ctx; u64 hidden; };','struct rntfs_emit_context { struct dir_context *ctx; u64 hidden; const struct en_state *profile; };')
 s=R(s,'swap_hidden(record)','swap_hidden(emit->profile,record)');s=R(s,'{ ctx, mount->journal_number }','{ ctx, mount->journal_number, mount->profile }')
 s=s.replace('inode->i_ino==SWAP_TARGET','inode->i_ino==mnt->profile->id[0]')
 s=R(s,'static u8 en_pin[SHA256_DIGEST_SIZE] __ro_after_init;\nstatic DEFINE_MUTEX(en_binding_lock);\nstatic bool en_bound;', '''#define MAX_ENROLLED_VOLUMES 16u
static u8 en_pin[MAX_ENROLLED_VOLUMES][SHA256_DIGEST_SIZE] __ro_after_init;
static unsigned int enrolled_count __ro_after_init;''')
 i=s.index(' if(S_ISREG(file_inode(f)->i_mode) && i_size_read(file_inode(f))==sizeof(en_pin))');j=s.index(' filp_close(f,NULL);',i)
 s=s[:i]+''' if(S_ISREG(file_inode(f)->i_mode)){
  loff_t size=i_size_read(file_inode(f));
  if(size>0&&size<=sizeof(en_pin)&&size%SHA256_DIGEST_SIZE==0){
   n=kernel_read(f,en_pin,size,&at);
   if(n==size){enrolled_count=size/SHA256_DIGEST_SIZE;rc=0;}else rc=n<0?n:-EIO;
  }
 }
'''+s[j:]
 s=R(s,' if(memcmp(digest,en_pin,sizeof(digest))){rc=-EKEYREJECTED;goto out;}', ''' {unsigned int slot=0;while(slot<enrolled_count&&memcmp(digest,en_pin[slot],sizeof(digest)))slot++;
  if(slot==enrolled_count){rc=-EKEYREJECTED;goto out;}}''')
 i=s.index(' mutex_lock(&en_binding_lock);');j=s.index('out:\n kvfree(candidate);',i)
 s=s[:i]+''' if(m->profile){rc=-EUCLEAN;goto out;}
 m->profile=candidate;candidate=NULL;rc=0;
 pr_info("NATIVE_ENROLLMENT_LOOKUP ino=%llu seq=%u bytes=%u groups=%u mount_local=1\\n",ino,info.sequence,EN_LEN,m->profile->count);
'''+s[j:]
 assert s.count('\tkfree(mount);')==2;s=s.replace('\tkfree(mount);','\tif (mount) kvfree(mount->profile);\n\tkfree(mount);')
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text();s=R(s,'static bool swap_hidden(u64 n) { return n==SWAP_RESERVED || n==SWAP_CONTROL; }','static bool swap_hidden(const struct en_state *enp,u64 n) {return enp&&(n==SWAP_RESERVED||n==SWAP_CONTROL);}')
 for fn,expr in [('expected','mnt->profile'),('home_check','((struct rntfs_sb *)sb->s_fs_info)->profile'),('guard_check','((struct rntfs_sb *)sb->s_fs_info)->profile'),('guard_write','((struct rntfs_sb *)sb->s_fs_info)->profile'),('audit','((struct rntfs_sb *)sb->s_fs_info)->profile'),('swap_mount','((struct rntfs_sb *)sb->s_fs_info)->profile'),('typed_map','((struct rntfs_sb *)inode->i_sb->s_fs_info)->profile'),('typed_buffered_write_iter','((struct rntfs_sb *)file_inode(iocb->ki_filp)->i_sb->s_fs_info)->profile')]:s=bind(s,fn,'const struct en_state *enp='+expr+';')
 p.write_text(s)
 p=dst/'super_kernel.h';s=p.read_text();s=bind(s,'super_checkpoint_group','const struct en_state *enp=mnt->profile;');p.write_text(s)
 p=dst/'session_state.h';s=p.read_text();s=bind(s,'ss_home','const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;');s=bind(s,'ss_close','const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;');s=R(s,'ss_wire(w->a,false,d)','ss_wire(mnt->profile,w->a,false,d)');p.write_text(s)
 p=dst/'session_wire.h';s=p.read_text()
 for fn in ('ss_off','ss_wire','ss_decode'):s=s.replace(fn+'(',fn+'(enp,',);s=s.replace(fn+'(enp,unsigned int',fn+'(const struct en_state *enp,unsigned int').replace(fn+'(enp,u8 *p',fn+'(const struct en_state *enp,u8 *p').replace(fn+'(enp,const u8 *p',fn+'(const struct en_state *enp,const u8 *p')
 for fn in ('ss_select','ss_publish','ss_replicate'):s=bind(s,fn,'const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;')
 p.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'module';mount_build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('MOUNT_LOCAL_MODULE_BUILT')
