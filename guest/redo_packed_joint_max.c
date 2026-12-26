/* SPDX-License-Identifier: GPL-2.0-only */
/* Maximum packed partial capacity/no-fit publication proof, confined to disposable guest PID1. */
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
#define SIZE (128*B)
#define FULL (32*B)
#define PART (32*B-17)
#define ROUNDS 1
#define USERS 8
#define PRESSURE 24
#define COMMON_BASE ",experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit"
#ifdef Q_HIGHWATER
#define COMMON COMMON_BASE ",experimental_redo_packed,experimental_redo_packed_highwater"
#else
#define COMMON COMMON_BASE ",experimental_redo_packed"
#endif
#ifdef Q_MULTI
#define MULTI ",experimental_redo_epoch_multiowner"
#else
#define MULTI ""
#endif
#ifdef Q_ADAPT
#define ADAPT ",experimental_redo_epoch_queue_adaptive"
#else
#define ADAPT ""
#endif
#define QUEUE ",experimental_redo_epoch_queue,experimental_redo_epoch_queue_partial" ADAPT
#ifdef Q_POOL_BATCH
#define POOL ",experimental_redo_packed_payload_batch"
#else
#define POOL ""
#endif
#ifdef Q_SHADOW_V2
#define FORMAT ",experimental_redo_packed_shadow_format"
#define POLICY FORMAT ",experimental_redo_packed_shadow_retire,experimental_redo_packed_shadow_fuse"
#define INIT "experimental_redo_async_init" COMMON MULTI QUEUE POLICY
#define LIVE "experimental_redo_async" COMMON MULTI QUEUE POLICY
#define NO_FUSE "experimental_redo_async" COMMON MULTI QUEUE FORMAT
#else
#define INIT "experimental_redo_async_init" COMMON MULTI QUEUE POOL ",experimental_redo_packed_fuse"
#define LIVE "experimental_redo_async" COMMON MULTI QUEUE POOL ",experimental_redo_packed_fuse"
#define NO_FUSE "experimental_redo_async" COMMON MULTI QUEUE
#endif
static const char *names[2]={"/mnt/frag-write.bin","/mnt/second-write.bin"};
static unsigned char expected[2][SIZE],actual[SIZE],bytes[PRESSURE][FULL];
static void stop(int good){printf("REDO_PACKED_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected[0][i]=(unsigned char)((17*i+9)%251+1);expected[1][i]=(unsigned char)((23*i+89)%251+1);}}
static int files(void){
#ifdef Q_MULTI
 return 2;
#else
 return 1;
#endif
}
static int __attribute__((unused)) owner(int i){return files()==2?i/4:0;}
static size_t __attribute__((unused)) count(int step){return step==0?FULL:PART;}
static off_t __attribute__((unused)) offset(int i,int step){return (files()==2?(i%4)*(SIZE/4):i*(SIZE/USERS))+(step==0?0:7);}
static void __attribute__((unused)) pattern(int n,int step){for(int i=0;i<n;i++)for(size_t j=0;j<count(step);j++)bytes[i][j]=(unsigned char)((17*j+19*i+13*step+37)%251+1);}
static void __attribute__((unused)) apply_expected(int n,int step){for(int i=0;i<n;i++)memcpy(expected[owner(i)]+offset(i,step),bytes[i],count(step));}
static void verify_fd(int fd,int own){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected[own],SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify_paths(void){for(int i=0;i<files();i++){int fd=open(names[i],O_RDONLY);ck(fd>=0,"open exact owner");verify_fd(fd,i);close(fd);}}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final recovery/drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_PACKED_CUT_READY");fflush(stdout);usleep(10000);}}
static int __attribute__((unused)) has_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,needle);if(hit){found=1;printf("KMSG: %s\n",hit);}}close(fd);return found;}
struct req{int fd;off_t off;size_t count;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;};
static struct req qs[PRESSURE];
static void __attribute__((unused)) *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}q->rc=pwrite(q->fd,q->data,q->count,q->off);q->err=errno;q->fs=q->sync=-2;if(q->rc==(ssize_t)q->count){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}return NULL;}
static void __attribute__((unused)) open_set(int n){for(int i=0;i<n;i++){qs[i].fd=open(names[owner(i)],O_RDWR|O_DSYNC);ck(qs[i].fd>=0,"original O_DSYNC FD");qs[i].data=bytes[i];}verify_paths();}
static void __attribute__((unused)) close_set(int n){for(int i=0;i<n;i++)ck(!close(qs[i].fd),"close original FD");}
static void __attribute__((unused)) launch(int n,int step){pthread_t ts[PRESSURE];pthread_barrier_t bar;pattern(n,step);for(int i=0;i<n;i++){qs[i].off=offset(i,step);qs[i].count=count(step);}ck(!pthread_barrier_init(&bar,NULL,n+1),"original synchronous callers barrier");
 for(int k=0;k<n;k++){int i=step&1?n-1-k:k;qs[i].bar=&bar;qs[i].rc=-2;ck(!pthread_create(&ts[i],NULL,writer,&qs[i]),"launch original caller");}
 int r=pthread_barrier_wait(&bar);ck(r==0||r==PTHREAD_BARRIER_SERIAL_THREAD,"release all callers");
 for(int i=0;i<n;i++){ck(!pthread_join(ts[i],NULL),"join original caller");printf("QUEUE_RC_%d=%zd errno=%d fsync=%d syncfs=%d\n",i,qs[i].rc,qs[i].err,qs[i].fs,qs[i].sync);}
 pthread_barrier_destroy(&bar);
}
static void __attribute__((unused)) ack_all(int n){for(int i=0;i<n;i++)ck(qs[i].rc==(ssize_t)qs[i].count&&!qs[i].fs&&!qs[i].sync,"original pwrite and both durable fences ACK");printf("QUEUE_ALL_ACK=%d\n",n);}
static void __attribute__((unused)) eio_all(int n){for(int i=0;i<n;i++)ck(qs[i].rc<0&&qs[i].err==EIO,"original caller EIO, no split fallback");printf("QUEUE_ALL_EIO=%d\n",n);}

static void __attribute__((unused)) trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void __attribute__((unused)) trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void __attribute__((unused)) trace_end(const char *label){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");printf("%s_BEGIN\n",label);char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);printf("%s_END\n",label);}
#ifdef Q_SHADOW_V2
static unsigned long long __attribute__((unused)) fusions(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual shadow summary");char line[4096];ssize_t n;unsigned long long r=0,b=0,f=0;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_SHADOW retires=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_SHADOW retires=%llu blocks=%llu fusions=%llu",&r,&b,&f)==3,"actual shadow counters");found++;}}close(fd);ck(found==1&&!r&&!b&&!f,"no shadow retirement for empty options seed");return f;}
#else
static unsigned long long __attribute__((unused)) fusions(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;unsigned long long v=0;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_FUSION fusions=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_FUSION fusions=%llu",&v)==1,"actual fused retirement count");found++;printf("KMSG: %s\n",hit);}}close(fd);ck(found==1,"exact one fusion summary");printf("PACK_FUSIONS=%llu\n",v);return v;}
#endif
#define NREQ USERS
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");baseline();module("/rust_ntfs.ko");
#if defined(Q_FUSE_RECOVER_PRIOR) || defined(Q_FUSE_RECOVER_NEW)
 pattern(NREQ,0);apply_expected(NREQ,0);
 #ifdef Q_FUSE_RECOVER_NEW
 pattern(NREQ,1);apply_expected(NREQ,1);
 #endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,NO_FUSE),"ordinary packed recovery of fused publication, fusion off");verify_paths();ck(!umount("/mnt"),"clean recovery unmount");native();stop(1);
#elif defined(Q_FUSE_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_packed_fuse")<0,"fusion does not admit old format");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit packed fusion init");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,NO_FUSE)<0&&errno==EBUSY,"same SB requires matching fusion policy");
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical fusion reattach");ck(!umount("/mnt2"),"second mount clean");
 ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"fusion online reconfigure refused");verify_paths();ck(!umount("/mnt"),"clean option seed");ck(fusions()==0,"no fuse for empty mount");native();stop(1);
#elif defined(Q_FUSE_CLEAN)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"ordinary fused checkpoint policy, actual occupancy trigger");open_set(NREQ);
 for(int step=0;step<ROUNDS;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ,step);verify_paths();}
 close_set(NREQ);ck(!umount("/mnt"),"complete durable fused drain");(void)fusions();ck(has_kmsg("RNTFS_REDO_EPOCH_PARTIAL members="),"actual partial counters");
#ifdef Q_ADAPT
 ck(has_kmsg("RNTFS_REDO_EPOCH_ADAPTIVE direct="),"actual adaptive counters");
#endif
ck(!has_kmsg("RNTFS_TEST_PACKED_FUSION"),"no test-only fuse trigger");native();stop(1);
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"prepared clean packed anchor, strict fuse policy");open_set(NREQ);
 launch(NREQ,0);ack_all(NREQ);apply_expected(NREQ,0);verify_paths();
 printf("FUSE_PRIOR_ACK=%d\n",NREQ);
 if(NREQ==USERS)ck(has_kmsg("RNTFS_EPOCH_QUEUE_COMMITTED members=8"),"exact old eight-member cert");
#ifdef Q_POOL_BATCH
 ck(has_kmsg("RNTFS_REDO_PACKED_POOL_BATCH_FIRST blocks=258 wrap=0"),"actual previous full-pool completion");
#endif
 trace_start();launch(NREQ,1);trace_end("FUSE_TRACE");
 #if defined(Q_FUSE_FAIL) || defined(Q_FUSE_WARM)
 eio_all(NREQ);ck(has_kmsg("RNTFS_TEST_PACKED_FUSION"),"actual attempted fused checkpoint and append");
 ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"terminal fences latch");ck(pread(qs[0].fd,actual,1,0)<0&&errno==EIO,"terminal read latch");
 #ifdef Q_FUSE_WARM
 close_set(NREQ);ck(!umount("/mnt"),"same-device terminal unmount");trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,NO_FUSE),"warm ambiguous second-edge recovery");trace_end("WARM_TRACE");
 pattern(NREQ,1);apply_expected(NREQ,1);verify_paths();ck(!umount("/mnt"),"warm recovery drain");native();stop(1);
 #else
 cut();
 #endif
 #else
 ack_all(NREQ);apply_expected(NREQ,1);verify_paths();ck(!has_kmsg("RNTFS_REDO_PACKED_FUSED_FIRST_RETIRE"),"full old capacity cannot fuse; standalone durable drain first");
#ifdef Q_SHADOW_V2
 ck(!has_kmsg("RNTFS_REDO_PACKED_SHADOW_FIRST_RETIRE")&&!has_kmsg("RNTFS_REDO_PACKED_SHADOW_FUSED_FIRST_RETIRE"),"full old max cannot shadow, ordinary HOME and tail required");
#endif
 printf("MAX_NO_FIT_ACK=%d\n",NREQ);cut();
 #endif
#endif
}
