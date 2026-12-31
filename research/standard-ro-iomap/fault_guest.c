/* SPDX-License-Identifier: GPL-2.0-only
 * Actual read completion fault, physically read-only QEMU fixture. */
#include <sys/klog.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
static unsigned char expected[B],data[B] __attribute__((aligned(4096)));
static char msgs[1<<20];
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int e=open("/expected",O_RDONLY);ck(e>=0&&read(e,expected,B)==B&&!close(e),"read independent expected first block");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int dev=open("/dev/vda",O_RDONLY),ro=0;ck(dev>=0&&!ioctl(dev,BLKROGET,&ro)&&ro==1&&!close(dev),"physically read-only guest device");
 ctl("/proc/sys/kernel/printk","3\n");
 module("/rust_ntfs.ko","standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1 ro_iomap=1");
 struct io boot=used();
 ck(!mount("/dev/vda","/mnt","rntfsroiodio",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_native_audit"),"RO mount");
 int f=open("/mnt/stream.bin",O_RDONLY|O_DIRECT);ck(f>=0,"direct target open");
 ck(pread(f,data,B,0)==B&&!memcmp(data,expected,B),"first good direct read");
 struct io pre=used();errno=0;ssize_t bad=pread(f,data,B,1500u*B);int error=errno;ck(bad==-1&&error==EIO,"actual target read completion EIO");
 struct io mid=used();errno=0;ssize_t next=pread(f,data,B,0);int refused=errno;ck(next==-1&&refused==EIO,"terminal refusal after device EIO");
 struct io post=used();ck(post.rd==mid.rd&&post.wr==mid.wr&&post.fl==mid.fl,"no second I/O after terminal error");
 ck(!close(f)&&!umount("/mnt"),"read-only unmount after error");struct io final=used();ck(final.wr==boot.wr&&final.fl==boot.fl,"whole run zero writes/flushes");
 printf("RO_IOMAP_FAULT read_errno=%d next_errno=%d read_sectors=%llu next_sectors=%llu written_sectors=%llu flushes=%llu\n",error,refused,mid.rd-pre.rd,post.rd-mid.rd,final.wr-boot.wr,final.fl-boot.fl);
 int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"cohort trace");msgs[nr]=0;
 /* printk level 3 suppresses KERN_ERR at the serial console. Retain the
  * actual vda block error from the kernel ring, not only syscall errno. */
 char *ioerr=strstr(msgs,"I/O error, dev vda");ck(ioerr!=NULL,"actual kernel vda error");char *errend=strchr(ioerr,'\n');ck(errend!=NULL,"error line end");printf("RO_IOMAP_BACKEND %.*s\n",(int)(errend-ioerr),ioerr);
 const char *tags[]={"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP "};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char *end=strchr(p,'\n');ck(end!=NULL,"summary end");printf("%.*s\n",(int)(end-p),p);}
 stop(1);return 0;
}
