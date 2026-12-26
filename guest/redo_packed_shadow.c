/* SPDX-License-Identifier: GPL-2.0-only */
/* New packed v2 witnessed shadow retirement proof, disposable guest PID1 only. */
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
#ifdef Q_PARTIAL
#define FULL (3*B)
#define PART (B+17)
#elif defined(Q_WIDE)
#define FULL (4*B)
#define PART FULL
#else
#define FULL B
#define PART FULL
#endif
#define ROUNDS 32
#define USERS 8
#define PRESSURE 24
#define COMMON_BASE ",experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit"
#define COMMON COMMON_BASE ",experimental_redo_packed,experimental_redo_packed_highwater"
#define FORMAT ",experimental_redo_packed_shadow_format"
#define RETIRE ",experimental_redo_packed_shadow_retire"
#ifdef Q_FUSED
#define FUSE ",experimental_redo_packed_shadow_fuse"
#else
#define FUSE ""
#endif
#ifdef Q_MULTI
#define MULTI ",experimental_redo_epoch_multiowner"
#else
#define MULTI ""
#endif
#define QUEUE ",experimental_redo_epoch_queue,experimental_redo_epoch_queue_partial"
#ifdef Q_ASYNC_PROOF
#define ASYNC_PROOF ",experimental_redo_packed_shadow_async"
#define WAIT_LOOPS 800
#else
#define ASYNC_PROOF ""
#define WAIT_LOOPS 200
#endif
#define INIT "experimental_redo_async_init" COMMON FORMAT MULTI QUEUE RETIRE FUSE ASYNC_PROOF
#define LIVE "experimental_redo_async" COMMON FORMAT MULTI QUEUE RETIRE FUSE ASYNC_PROOF
#define CONTROL "experimental_redo_async" COMMON FORMAT MULTI QUEUE
#define OLD_INIT "experimental_redo_async_init" COMMON MULTI QUEUE
#define OLD_LIVE "experimental_redo_async" COMMON MULTI QUEUE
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
static size_t __attribute__((unused)) count(int step){return step<2?FULL:PART;}
static off_t __attribute__((unused)) offset(int i,int step){
#ifdef Q_DISJOINT
 return (step*USERS+i)*B;
#else
 off_t lane=files()==2?(i%4)*(SIZE/4):i*(SIZE/USERS);
 #ifdef Q_PARTIAL
 return lane+(step<2?0:B-7);
 #else
 (void)step;return lane;
 #endif
#endif
}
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
#ifdef Q_CRC_CPU
static void require_optimized_crc(void){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual CPU-dispatched CRC report");char b[4096];ssize_t n;int found=0;unsigned flags=0,opt=0;
 while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;char *hit=strstr(b,"RNTFS_PACKED_NATIVE_CRC32C flags=");if(hit){ck(sscanf(hit,"RNTFS_PACKED_NATIVE_CRC32C flags=%u optimized=%u",&flags,&opt)==2,"parse actual dispatch");found++;printf("KMSG: %s\n",hit);}}
 close(fd);ck(found==1&&opt==1&&(flags&4),"actual CPU-optimized CRC32C dispatch, not presumed");
}
#endif
static int __attribute__((unused)) wait_kmsg(const char *needle){
 for(int i=0;i<WAIT_LOOPS;i++){if(has_kmsg(needle))return 1;usleep(5000);}return 0;
}
static void __attribute__((unused)) shadow_stats(int expected){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual shadow summary");char line[4096];ssize_t n;unsigned long long r=0,b=0,f=0;int found=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_SHADOW retires=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_SHADOW retires=%llu blocks=%llu fusions=%llu",&r,&b,&f)==3,"actual shadow counters");found++;printf("KMSG: %s\n",hit);}}
 close(fd);ck(found==1&&f<=r,"one shadow summary");if(expected==0)ck(!r&&!b&&!f,"no shadow retirement for disjoint/control");else if(expected>0)ck(r>0&&b>0,"actual shadow retirement");
#ifdef Q_FUSED
 if(expected>0)ck(f>0,"actual shadow fusion");
#else
 ck(!f,"no fusion in standalone policy");
#endif
 printf("SHADOW_RETIRES=%llu\nSHADOW_BLOCKS=%llu\nSHADOW_FUSIONS=%llu\n",r,b,f);
}
#ifdef Q_ASYNC_PROOF
static void async_stats(void){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual off-lock proof summary");char line[4096];ssize_t n;unsigned long long c=0,r=0,b=0,a=0;int found=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_SHADOW_ASYNC captures=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_SHADOW_ASYNC captures=%llu retires=%llu fallbacks=%llu proof_acks=%llu",&c,&r,&b,&a)==4,"actual proof counters");found++;printf("KMSG: %s\n",hit);}}
 close(fd);ck(found==1&&c==r+b,"every clean captured proof retired shadow or ordinary HOME");printf("ASYNC_CAPTURES=%llu\nASYNC_RETIRES=%llu\nASYNC_FALLBACKS=%llu\nASYNC_PROOF_ACKS=%llu\n",c,r,b,a);
}
#endif
static void __attribute__((unused)) ack_writes(int n){for(int i=0;i<n;i++)ck(qs[i].rc==(ssize_t)qs[i].count,"original O_DSYNC pwrite ACK before/through worker error");printf("SHADOW_WRITE_ACK=%d\n",n);}
static void __attribute__((unused)) latch(void){int e=0;for(int i=0;i<WAIT_LOOPS;i++){if(fsync(qs[0].fd)<0){e=errno;break;}usleep(5000);}ck(e==EIO,"actual worker/append error latch");ck(syncfs(qs[0].fd)<0&&errno==EIO,"syncfs terminal latch");ck(pread(qs[0].fd,actual,1,0)<0&&errno==EIO,"read terminal latch");}
#define NREQ USERS
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");baseline();module("/rust_ntfs.ko");
#if defined(Q_REFUSE)
 trace_start();
 #ifdef Q_OLD_CONTROL
 ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_LIVE)<0&&errno==EUCLEAN,"v1 reader refuses nonzero v2 anchor");
 ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_INIT)<0&&errno==EUCLEAN,"v1 init refuses nonzero v2 anchor");
 #else
 ck(mount("/dev/vda","/mnt","rustntfs",0,CONTROL)<0&&errno==EUCLEAN,"v2 reader refuses invalid required witness/other format");
 ck(mount("/dev/vda","/mnt","rustntfs",0,INIT)<0&&errno==EUCLEAN,"v2 init refuses nonzero anchor");
 #endif
 trace_end("REFUSE_TRACE");stop(1);
#elif defined(Q_RECOVER)
 for(int step=0;step<Q_STEPS;step++){pattern(NREQ,step);apply_expected(NREQ,step);}
 trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,CONTROL),"ordinary v2 recovery with shadow policy disabled");trace_end("RECOVER_TRACE");
 verify_paths();ck(!umount("/mnt"),"clean recovery unmount");native();stop(1);
#elif defined(Q_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_INIT)<0&&errno==EOPNOTSUPP,"explicit incompatible shadow format required");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON FORMAT MULTI QUEUE ",experimental_redo_packed_shadow_fuse")<0&&errno==EINVAL,"shadow fusion requires shadow retirement");
 ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_redo_packed_payload_batch")<0&&errno==EOPNOTSUPP,"unqualified old pool callback refused in v2");
#ifdef Q_ASYNC_PROOF
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON FORMAT MULTI QUEUE ASYNC_PROOF)<0&&errno==EINVAL,"async proof requires shadow retirement");
 ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_redo_packed_shadow_fuse")<0&&errno==EINVAL,"async proof incompatible with fusion");
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit new witness format init");
 ck(has_kmsg("RNTFS_PACKED_NATIVE_CRC32C flags="),"actual kernel CRC implementation passed exact preflight");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,CONTROL)<0&&errno==EBUSY,"same SB requires matching shadow policy");
#ifdef Q_ASYNC_PROOF
 ck(mount("/dev/vda","/mnt2","rustntfs",0,CONTROL RETIRE)<0&&errno==EBUSY,"same SB also requires async proof policy");
#endif
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical shadow reattach");ck(!umount("/mnt2"),"second mount clean");
 ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"shadow online reconfigure refused");verify_paths();ck(!umount("/mnt"),"clean empty format seed");shadow_stats(0);
#ifdef Q_ASYNC_PROOF
 async_stats();
#endif
 native();stop(1);
#elif defined(Q_CLEAN)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"ordinary strict shadow policy");open_set(NREQ);
 for(int step=0;step<ROUNDS;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ,step);verify_paths();}
 close_set(NREQ);ck(!umount("/mnt"),"full native-compatible durable drain including retained suffix");shadow_stats(1);ck(!has_kmsg("RNTFS_TEST_PACKED_SHADOW"),"normal module no deterministic timing hooks");
#ifdef Q_ASYNC_PROOF
 async_stats();
#endif
 native();stop(1);
#elif defined(Q_DISJOINT)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"disjoint control with shadow policy");open_set(NREQ);
 launch(NREQ,0);ack_all(NREQ);apply_expected(NREQ,0);verify_paths();trace_start();launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ,1);
 ck(wait_kmsg("RNTFS_REDO_MERGED_FIRST_RETIRE"),"actual ordinary HOME retirement for disjoint groups");trace_end("DISJOINT_TRACE");verify_paths();
 for(int step=2;step<4;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ,step);verify_paths();}
 close_set(NREQ);ck(!umount("/mnt"),"clean disjoint drain");shadow_stats(0);
#ifdef Q_ASYNC_PROOF
 async_stats();
#endif
 native();stop(1);
#elif defined(Q_WRAP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"wrap witnessed shadow fusion");open_set(NREQ);
 for(int step=0;step<40;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ,step);verify_paths();}
 ck(has_kmsg("RNTFS_REDO_PACKED_SHADOW_FUSED_FIRST_RETIRE"),"actual shadow fusions before ring wrap");printf("SHADOW_WRAP_ACK=%d\n",40*NREQ);cut();
#elif defined(Q_ASYNC_PROOF)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"prepared off-lock witnessed shadow mount");open_set(NREQ);
 launch(NREQ,0);ack_all(NREQ);apply_expected(NREQ,0);verify_paths();
 trace_start();launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ,1);verify_paths();
 ck(wait_kmsg("RNTFS_TEST_PACKED_SHADOW_ASYNC_CAPTURE"),"actual immutable A/B capture outside writer lock");
 launch(NREQ,2);ack_all(NREQ);apply_expected(NREQ,2);verify_paths();
 ck(has_kmsg("RNTFS_REDO_PACKED_SHADOW_ASYNC_FIRST_ACK"),"actual newer durable epoch while proof outstanding");
 printf("SHADOW_ASYNC_THIRD_ACK=%d\n",NREQ);
 #if defined(Q_FAIL)||defined(Q_WARM)
 latch();trace_end("ASYNC_TRACE");
 #else
 ck(wait_kmsg("RNTFS_REDO_PACKED_SHADOW_ASYNC_FIRST_RETIRE"),"actual captured prefix tail durable, newer suffix preserved");
 trace_end("ASYNC_TRACE");cut();
 #endif
 #ifdef Q_WARM
 close_set(NREQ);ck(!umount("/mnt"),"same-device terminal unmount");trace_start();
 ck(!mount("/dev/vda","/mnt","rustntfs",0,CONTROL),"warm selected proof frontier recovery");trace_end("WARM_TRACE");
 verify_paths();ck(!umount("/mnt"),"warm full drain");native();stop(1);
 #else
 cut();
 #endif
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"prepared v2 witness anchor");open_set(NREQ);
#ifdef Q_CRC_CPU
 require_optimized_crc();
#endif
 launch(NREQ,0);ack_all(NREQ);apply_expected(NREQ,0);verify_paths();printf("SHADOW_FIRST_ACK=%d\n",NREQ);
 #ifdef Q_FUSED
 launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ,1);verify_paths();printf("SHADOW_SECOND_ACK=%d\n",NREQ);
 trace_start();launch(NREQ,2);
  #if defined(Q_FAIL) || defined(Q_WARM)
  eio_all(NREQ);latch();trace_end("SHADOW_TRACE");
  #else
  ack_all(NREQ);apply_expected(NREQ,2);verify_paths();ck(has_kmsg("RNTFS_REDO_PACKED_SHADOW_FUSED_FIRST_RETIRE"),"actual shared shadow publication, no HOME");trace_end("SHADOW_TRACE");printf("SHADOW_THIRD_ACK=%d\n",NREQ);cut();
  #endif
 #else
 trace_start();launch(NREQ,1);
  #if defined(Q_FAIL) || defined(Q_WARM)
  ack_writes(NREQ);apply_expected(NREQ,1);latch();trace_end("SHADOW_TRACE");
  #else
  ack_all(NREQ);apply_expected(NREQ,1);ck(wait_kmsg("RNTFS_REDO_PACKED_SHADOW_FIRST_RETIRE"),"actual standalone shadow tail retirement");verify_paths();trace_end("SHADOW_TRACE");printf("SHADOW_SECOND_ACK=%d\n",NREQ);cut();
  #endif
 #endif
 #ifdef Q_WARM
 close_set(NREQ);ck(!umount("/mnt"),"same-device terminal unmount");trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,CONTROL),"warm selected witnessed frontier recovery");trace_end("WARM_TRACE");
  #ifdef Q_FUSED
 pattern(NREQ,2);apply_expected(NREQ,2);
  #endif
 verify_paths();ck(!umount("/mnt"),"warm full drain");native();stop(1);
 #else
 cut();
 #endif
#endif
}
