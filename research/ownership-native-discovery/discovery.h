/* SPDX-License-Identifier: GPL-2.0-only
 * Clean enrolled fixture only: the external object is just a trusted digest.
 * Resolve the profile bytes through NTFS root index and native file reader,
 * check the pin before trusting ANY profile field, then existing native census.
 * One module instance binds exactly one immutable baseline, not a general
 * untrusted-volume enrollment or recovery provider.
 */
#include <crypto/sha2.h>
static u8 en_pin[SHA256_DIGEST_SIZE] __ro_after_init;
static DEFINE_MUTEX(en_binding_lock);
static bool en_bound;
static int __init en_load(void)
{
 struct file *f=filp_open("/roadntfs-test-pin",O_RDONLY|O_NOFOLLOW,0);
 loff_t at=0;ssize_t n;int rc=-EINVAL;
 if(IS_ERR(f))return PTR_ERR(f);
 if(S_ISREG(file_inode(f)->i_mode) && i_size_read(file_inode(f))==sizeof(en_pin)){
  n=kernel_read(f,en_pin,sizeof(en_pin),&at);rc=n==sizeof(en_pin)?0:n<0?n:-EIO;
 }
 filp_close(f,NULL);return rc;
}
static int en_native_bind(struct super_block *sb,const struct rntfs_info *root)
{
 static const u8 name[]="lab-control.bin";
 struct rntfs_sb *m=sb->s_fs_info;u8 *dir=NULL,*file=NULL,*work=NULL,*p=NULL;
 size_t ws=rntfs_index_workspace_size(),at;struct en_state *candidate=NULL;
 struct rntfs_info info={};u64 ino=0;u8 digest[SHA256_DIGEST_SIZE];int rc=-ENOMEM;
 if(!m||!m->parser||!root||!root->directory||!ws||ws>(1U<<20))return -EOPNOTSUPP;
 dir=kmalloc(EN_B,GFP_NOFS);file=kmalloc(EN_B,GFP_NOFS);
 work=kvmalloc(ws,GFP_NOFS);p=kvmalloc(EN_LEN,GFP_NOFS);candidate=kvzalloc(sizeof(*candidate),GFP_NOFS);
 if(!dir||!file||!work||!p||!candidate)goto out;
 rc=rntfs_index_lookup(sb,m->parser,5,root->sequence,m->upcase,name,sizeof(name)-1,dir,file,work,ws,&ino,&info);
 if(rc!=1){rc=rc<0?rc:-ENOENT;goto out;}
 if(info.directory||info.reserved[0]||info.size!=22ULL*EN_B){rc=-EOPNOTSUPP;goto out;}
 for(at=0;at<EN_LEN;){
  size_t n=min_t(size_t,EN_B,EN_LEN-at);
  rc=rntfs_file_read(sb,m->parser,ino,info.sequence,16ULL*EN_B+at,p+at,n,file,EN_B);
  if(rc!=n){rc=rc<0?rc:-EIO;goto out;}at+=n;
 }
 sha256(p,EN_LEN,digest);
 if(memcmp(digest,en_pin,sizeof(digest))){rc=-EKEYREJECTED;goto out;}
 rc=en_parse(candidate,p);if(rc)goto out;
 if(candidate->id[2]!=ino||candidate->seq[2]!=info.sequence){rc=-EUCLEAN;goto out;}
 /* Explicit ordinary clean native primary+mirror guards on every admission:
  * this narrower path does not install a recovery handler. */
 for(at=0;at<2;at++){
  rc=rntfs_read_disk(sb,at?candidate->mm:candidate->dm,file,EN_B);
  if(rc||memcmp(file,candidate->guards+at*EN_B,EN_B)){rc=rc?rc:-EOPNOTSUPP;goto out;}
 }
 mutex_lock(&en_binding_lock);
 if(en_bound){rc=memcmp(&en,candidate,sizeof(en))?-ESTALE:0;}
 else{memcpy(&en,candidate,sizeof(en));en_bound=true;rc=0;}
 mutex_unlock(&en_binding_lock);
 if(!rc)pr_info("NATIVE_ENROLLMENT_LOOKUP ino=%llu seq=%u bytes=%u groups=%u\n",ino,info.sequence,EN_LEN,candidate->count);
out:
 kvfree(candidate);kvfree(p);kvfree(work);kfree(file);kfree(dir);return rc;
}
