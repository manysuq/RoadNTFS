/* SPDX-License-Identifier: GPL-2.0-only */
/* A1 v3 disjoint same-inode pair proof. Disposable guest PID1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#ifdef EPOCH_LARGE
#define PART (16*B)
#else
#define PART (8*B)
#endif
#define LAST (SIZE-PART)
#define LIVE "experimental_redo_async,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"
#ifdef EPOCH_BUNDLE
#define BUNDLE_OPT ",experimental_redo_epoch_bundle"
#else
#define BUNDLE_OPT ""
#endif
#define INIT "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit" BUNDLE_OPT
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],actual[SIZE],pa[PART],pb[PART];
static void stop(int good){printf("REDO_EPOCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++)expected[i]=(unsigned char)((i*17+9)%251+1);}
static void __attribute__((unused)) pattern(int step){for(size_t i=0;i<PART;i++){pa[i]=(unsigned char)((i*29+17+step*13)%251+1);pb[i]=(unsigned char)((i*37+41+step*17)%251+1);}}
static void __attribute__((unused)) apply_expected(void){memcpy(expected,pa,PART);memcpy(expected+LAST,pb,PART);}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) verify_path(void){int fd=open(path,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after epoch recovery/drain");verify_path();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_EPOCH_CUT_READY");fflush(stdout);usleep(10000);}}
static int __attribute__((unused)) has_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,needle);if(hit){found=1;printf("KMSG: %s\n",hit);}}close(fd);return found;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;};
static void __attribute__((unused)) *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->fs=q->sync=-2;if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}return NULL;}
static void __attribute__((unused)) pair(int a,int b,off_t second,struct req*q,struct req*r){pthread_t t,u;pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,3),"two original synchronous callers barrier");*q=(struct req){.fd=a,.off=0,.data=pa,.bar=&bar};*r=(struct req){.fd=b,.off=second,.data=pb,.bar=&bar};ck(!pthread_create(&t,NULL,writer,q)&&!pthread_create(&u,NULL,writer,r),"launch two original writers distinct FDs");int x=pthread_barrier_wait(&bar);ck(x==0||x==PTHREAD_BARRIER_SERIAL_THREAD,"release synchronous pair");ck(!pthread_join(t,NULL)&&!pthread_join(u,NULL),"both calls joined");pthread_barrier_destroy(&bar);printf("PAIR_RC_A=%zd errno=%d fsync=%d syncfs=%d\nPAIR_RC_B=%zd errno=%d fsync=%d syncfs=%d\n",q->rc,q->err,q->fs,q->sync,r->rc,r->err,r->fs,r->sync);}
static void __attribute__((unused)) both_ack(const struct req*a,const struct req*b){ck(a->rc==PART&&b->rc==PART&&!a->fs&&!a->sync&&!b->fs&&!b->sync,"both actual pwrite and durable fences ACK");}
#if defined(EPOCH_POSTFLUSH_FAIL)
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL),"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");puts("EPOCH_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);puts("EPOCH_TRACE_END");}
#endif
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");module("/rust_ntfs.ko");baseline();
#if defined(EPOCH_RECOVER_NEW) || defined(EPOCH_RECOVER_OLD)
#ifdef EPOCH_RECOVER_NEW
 pattern(0);apply_expected();
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"explicit v3 recovery mount");verify_path();ck(!umount("/mnt"),"clean epoch recovery unmount");native();stop(1);
#elif defined(EPOCH_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_epoch")<0&&errno==EINVAL,"epoch without async refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_marker_fua")<0&&errno==EINVAL,"epoch v2-only FUA refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_borrow_input")<0&&errno==EINVAL,"epoch v2-only borrow flag refused");
#ifdef EPOCH_BUNDLE
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_batch_payload,experimental_group_commit,experimental_redo_epoch_bundle")<0&&errno==EINVAL,"bundle requires epoch");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_group_commit,experimental_redo_epoch_bundle")<0&&errno==EINVAL,"bundle requires payload batch");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_batch_payload,experimental_redo_epoch_bundle")<0&&errno==EINVAL,"bundle requires group policy");
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit zero-anchor v3 initialize");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_redo_async,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit")<0&&errno==EBUSY,"live same SB v2/v3 mismatch refused");
#ifdef EPOCH_BUNDLE
 ck(mount("/dev/vda","/mnt2","rustntfs",0,LIVE ",experimental_group_commit")<0&&errno==EBUSY,"live same SB bundle mismatch refused");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_REMOUNT,"experimental_redo_epoch_bundle")<0,"bundle reconfigure refused");
#endif
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE ",experimental_group_commit" BUNDLE_OPT),"same live v3 flags reattach");ck(!umount("/mnt2"),"second v3 clean unmount");
 verify_path();ck(!umount("/mnt"),"clean v3 initialize unmount");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async")<0,"v2 may not reinterpret v3 anchor");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch")<0,"v3 cannot reinitialize nonzero anchor");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"explicit v3 reopen");verify_path();ck(!umount("/mnt"),"clean v3 reopen");native();stop(1);
#else
#if defined(EPOCH_POSTFLUSH_FAIL) || defined(EPOCH_TAIL_FAIL)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit" BUNDLE_OPT),"existing clean v3 epoch group mount");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit v3 epoch group mount");
#endif
 int a=open(path,O_RDWR|O_DSYNC),b=open(path,O_RDWR|O_DSYNC);ck(a>=0&&b>=0&&a!=b,"same inode distinct original O_DSYNC FDs");verify_fd(a);struct req x,y;
#if defined(EPOCH_CLEAN) || defined(EPOCH_LARGE)
 for(int i=0;i<16;i++){pattern(i);pair(a,b,LAST,&x,&y);both_ack(&x,&y);apply_expected();verify_fd(a);}
 ck(has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED members=2"),"actual epoch group happened during wrap workload");close(a);close(b);ck(!umount("/mnt"),"clean epoch wrap final drain");ck(has_kmsg("RNTFS_REDO_EPOCH groups="),"durable epoch counters");
#ifdef EPOCH_BUNDLE
 ck(has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles="),"durable epoch payload bundle counters");
#endif
 native();stop(1);
#elif defined(EPOCH_OVERLAP_CONTROL)
 pattern(0);pair(a,b,0,&x,&y);both_ack(&x,&y);ck(!has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED"),"overlapping ranges not grouped");
 ck(pread(a,actual,SIZE,0)==SIZE,"read overlap control");ck((!memcmp(actual,pa,PART)||!memcmp(actual,pb,PART))&&!memcmp(actual+PART,expected+PART,SIZE-PART),"overlap singleton whole final version");memcpy(expected,actual,SIZE);
 close(a);close(b);ck(!umount("/mnt"),"overlap control drain");native();stop(1);
#elif defined(EPOCH_PAYLOAD_FAIL) || defined(EPOCH_MARKER_FAIL) || defined(EPOCH_POSTFLUSH_FAIL)
 pattern(0);
#ifdef EPOCH_POSTFLUSH_FAIL
 trace_start();
#endif
 pair(a,b,LAST,&x,&y);
#ifdef EPOCH_POSTFLUSH_FAIL
 trace_end();
#endif
 ck(x.rc<0&&y.rc<0&&x.err==EIO&&y.err==EIO,"both original writers EIO, no split fallback");ck(!has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED"),"failed certificate no group ACK");ck(has_kmsg("RNTFS_EPOCH_GROUP_FAILED members=2"),"actual two-member attempt failed");ck(fsync(a)<0&&errno==EIO,"fsync latch");ck(syncfs(a)<0&&errno==EIO,"syncfs latch");ck(pread(a,actual,B,0)<0&&errno==EIO,"read latch");ck(pwrite(a,pa,B,0)<0&&errno==EIO,"write latch");cut();
#elif defined(EPOCH_WORKER_FAIL) || defined(EPOCH_TAIL_FAIL)
 pattern(0);pair(a,b,LAST,&x,&y);both_ack(&x,&y);ck(has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED members=2"),"actual durable group before background fault");apply_expected();
 int failed=0;for(int i=0;i<100;i++){usleep(20000);if(fsync(a)<0){failed=errno==EIO;break;}}
 ck(failed,"background epoch checkpoint failure after ACK");ck(syncfs(a)<0&&errno==EIO,"syncfs latch");ck(pread(a,actual,B,0)<0&&errno==EIO,"read latch");ck(pwrite(a,pa,B,0)<0&&errno==EIO,"write latch");cut();
#else
 pattern(0);pair(a,b,LAST,&x,&y);both_ack(&x,&y);ck(has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED members=2"),"actual nonadjacent different-FD epoch certificate");apply_expected();verify_fd(a);verify_fd(b);cut();
#endif
#endif
}
