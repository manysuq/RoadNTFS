/* SPDX-License-Identifier: GPL-2.0-only
 * Physically RO actual concurrent EIO/revoke/cancel before lower submit. */
#include <pthread.h>
#include <stdbool.h>
#include <sys/klog.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
static unsigned char expected[B],first[B] __attribute__((aligned(4096))),other[B] __attribute__((aligned(4096)));
static char msgs[1<<20];static int shared_fd,delayed_errno;static ssize_t delayed_ret;
static void *delayed(void *arg){(void)arg;errno=0;delayed_ret=pread(shared_fd,other,B,1501u*B);delayed_errno=errno;return NULL;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int e=open("/expected",O_RDONLY);ck(e>=0&&read(e,expected,B)==B&&!close(e),"read independent expected first block");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int dev=open("/dev/vda",O_RDONLY),ro=0;ck(dev>=0&&!ioctl(dev,BLKROGET,&ro)&&ro==1&&!close(dev),"physically read-only guest device");ctl("/proc/sys/kernel/printk","3\n");
 module("/rust_ntfs.ko","standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1 ro_iomap=1");
 struct io boot=used();ck(!mount("/dev/vda","/mnt","rntfsroiodio",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_native_audit"),"RO mount");
 shared_fd=open("/mnt/stream.bin",O_RDONLY|O_DIRECT);ck(shared_fd>=0,"direct target open");ck(pread(shared_fd,first,B,0)==B&&!memcmp(first,expected,B),"first good direct read");
 struct io pre=used();pthread_t th;ck(!pthread_create(&th,NULL,delayed,NULL),"concurrent delayed reader");bool seen=false;
 for(unsigned i=0;i<200;i++){int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"read current kernel ring");msgs[n]=0;if(strstr(msgs,"RO_IOMAP_REVOKE_WAIT file_offset=6148096")){seen=true;break;}usleep(5000);}
 ck(seen,"delayed real pre-submit marker");errno=0;ssize_t bad=pread(shared_fd,first,B,1500u*B);int error=errno;ck(bad==-1&&error==EIO,"actual concurrent target backend EIO");
 ck(!pthread_join(th,NULL),"drained delayed request");ck(delayed_ret==-1&&(delayed_errno==EIO||delayed_errno==EUCLEAN),"delayed preflight request canceled before lower read");
 struct io mid=used();ck(mid.rd-pre.rd==B/512&&mid.wr==pre.wr&&mid.fl==pre.fl,"only actual faulted READ was submitted, no canceled I/O");
 errno=0;ssize_t next=pread(shared_fd,first,B,0);int refused=errno;ck(next==-1&&refused==EIO,"terminal refusal after device EIO");
 struct io post=used();ck(post.rd==mid.rd&&post.wr==mid.wr&&post.fl==mid.fl,"no second I/O after terminal error");
 ck(!close(shared_fd)&&!umount("/mnt"),"read-only unmount after error");struct io final=used();ck(final.wr==boot.wr&&final.fl==boot.fl,"whole run zero writes/flushes");
 printf("RO_IOMAP_REVOKE_RESULT read_errno=%d delayed_errno=%d next_errno=%d read_sectors=%llu next_sectors=%llu written_sectors=%llu flushes=%llu\n",error,delayed_errno,refused,mid.rd-pre.rd,post.rd-mid.rd,final.wr-boot.wr,final.fl-boot.fl);
 int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"cohort trace");msgs[nr]=0;
 const char *tags[]={"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP ","RO_IOMAP_BIO ","RO_IOMAP_REVOKE_WAIT ","I/O error, dev vda"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char *end=strchr(p,'\n');ck(end!=NULL,"summary end");printf("%s%.*s\n",i==5?"RO_IOMAP_BACKEND ":"",(int)(end-p),p);}
 stop(1);return 0;
}
