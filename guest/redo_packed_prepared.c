/* SPDX-License-Identifier: GPL-2.0-only */
/* Prepared async fusion proof, confined to disposable guest PID1. */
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
#ifdef Q_MAX
#define SIZE (128*B)
#define PART (32*B)
#define ROUNDS 1
#else
#define SIZE (32*B)
#ifdef Q_LARGE
#define PART (4*B)
#define ROUNDS 8
#else
#ifdef Q_PREP_SINGLE
#define PART 512
#else
#define PART B
#endif
#define ROUNDS 32
#endif
#endif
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
#define QUEUE ",experimental_redo_epoch_queue"
#define INIT "experimental_redo_async_init" COMMON MULTI QUEUE ",experimental_redo_packed_fuse,experimental_redo_packed_prepared_fuse"
#define LIVE "experimental_redo_async" COMMON MULTI QUEUE ",experimental_redo_packed_fuse,experimental_redo_packed_prepared_fuse"
#define SYNC_FUSE "experimental_redo_async" COMMON MULTI QUEUE ",experimental_redo_packed_fuse"
#define NO_FUSE "experimental_redo_async" COMMON MULTI QUEUE
static const char *names[2]={"/mnt/frag-write.bin","/mnt/second-write.bin"};
static unsigned char expected[2][SIZE],actual[SIZE],bytes[PRESSURE][PART];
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
static off_t __attribute__((unused)) offset(int i){
#ifdef Q_PRESSURE
 return i*B;
#elif defined(Q_PREP_SINGLE)
 return 17; /* partial block exact RMW; preserve surrounding bytes */
#elif defined(Q_CONTROL)
 return 0;
#else
 return files()==2?(i%4)*(SIZE/4):i*(SIZE/USERS);
#endif
}
static void __attribute__((unused)) pattern(int n,int step){for(int i=0;i<n;i++)for(size_t j=0;j<PART;j++)bytes[i][j]=(unsigned char)((17*j+19*i+13*step+37)%251+1);}
static void __attribute__((unused)) apply_expected(int n){for(int i=0;i<n;i++)memcpy(expected[owner(i)]+offset(i),bytes[i],PART);}
static void verify_fd(int fd,int own){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected[own],SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify_paths(void){for(int i=0;i<files();i++){int fd=open(names[i],O_RDONLY);ck(fd>=0,"open exact owner");verify_fd(fd,i);close(fd);}}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final recovery/drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_PACKED_CUT_READY");fflush(stdout);usleep(10000);}}
static int __attribute__((unused)) has_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,needle);if(hit){found=1;printf("KMSG: %s\n",hit);}}close(fd);return found;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;};
static struct req qs[PRESSURE];
static void __attribute__((unused)) *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->fs=q->sync=-2;if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}return NULL;}
static void __attribute__((unused)) open_set(int n){for(int i=0;i<n;i++){qs[i].fd=open(names[owner(i)],O_RDWR|O_DSYNC);ck(qs[i].fd>=0,"original O_DSYNC FD");qs[i].off=offset(i);qs[i].data=bytes[i];}verify_paths();}
static void __attribute__((unused)) close_set(int n){for(int i=0;i<n;i++)ck(!close(qs[i].fd),"close original FD");}
static void __attribute__((unused)) launch(int n,int step){pthread_t ts[PRESSURE];pthread_barrier_t bar;pattern(n,step);ck(!pthread_barrier_init(&bar,NULL,n+1),"original synchronous callers barrier");
 for(int k=0;k<n;k++){int i=step&1?n-1-k:k;qs[i].bar=&bar;qs[i].rc=-2;ck(!pthread_create(&ts[i],NULL,writer,&qs[i]),"launch original caller");}
 int r=pthread_barrier_wait(&bar);ck(r==0||r==PTHREAD_BARRIER_SERIAL_THREAD,"release all callers");
 for(int i=0;i<n;i++){ck(!pthread_join(ts[i],NULL),"join original caller");printf("QUEUE_RC_%d=%zd errno=%d fsync=%d syncfs=%d\n",i,qs[i].rc,qs[i].err,qs[i].fs,qs[i].sync);}
 pthread_barrier_destroy(&bar);
}
static void __attribute__((unused)) ack_all(int n){for(int i=0;i<n;i++)ck(qs[i].rc==PART&&!qs[i].fs&&!qs[i].sync,"original pwrite and both durable fences ACK");printf("QUEUE_ALL_ACK=%d\n",n);}
static void __attribute__((unused)) eio_all(int n){for(int i=0;i<n;i++)ck(qs[i].rc<0&&qs[i].err==EIO,"original caller EIO, no split fallback");printf("QUEUE_ALL_EIO=%d\n",n);}

static void __attribute__((unused)) trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void __attribute__((unused)) trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void __attribute__((unused)) trace_end(const char *label){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");printf("%s_BEGIN\n",label);char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);printf("%s_END\n",label);}
static unsigned long long __attribute__((unused)) fusions(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;unsigned long long v=0;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_FUSION fusions=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_FUSION fusions=%llu",&v)==1,"actual fused retirement count");found++;printf("KMSG: %s\n",hit);}}close(fd);ck(found==1,"exact one fusion summary");printf("PACK_FUSIONS=%llu\n",v);return v;}
#define NREQ (PART==512?1:USERS)

static int __attribute__((unused)) quiet_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);if(fd<0)return 0;char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;if(strstr(line,needle)){found=1;break;}}close(fd);return found;}
static void __attribute__((unused)) wait_kmsg(const char *needle){int seen=0;for(int i=0;i<800;i++){if(quiet_kmsg(needle)){seen=1;break;}usleep(10000);}ck(seen,needle);}
static void __attribute__((unused)) prepared_stats(int minoffers,int claims,int minwaits){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open actual prepared stats");char line[4096];ssize_t n;unsigned long long o=0,c=0,f=0,d=0,w=0,app=0,ha=0,p=0,s=0;int found=0,wfound=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_PREPARED offers=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_PREPARED offers=%llu claims=%llu fused=%llu declined=%llu",&o,&c,&f,&d)==4,"actual prepared handoff stats");found++;printf("KMSG: %s\n",hit);}hit=strstr(line,"RNTFS_REDO_OVERLAP appends=");if(hit){ck(sscanf(hit,"RNTFS_REDO_OVERLAP appends=%llu home_acks=%llu prefixes=%llu suffix=%llu waits=%llu",&app,&ha,&p,&s,&w)==5,"actual overlap stats");wfound++;}}close(fd);ck(found==1&&wfound==1&&o>=minoffers&&o==c+d&&f<=c&&w>=(unsigned)minwaits,"every READY offer owned or declined, actual wait bound");if(claims>=0)ck(c==(unsigned)claims,"exact prepared claims");printf("PREP_OFFERS=%llu\nPREP_CLAIMS=%llu\nPREP_FUSED=%llu\nPREP_DECLINED=%llu\nPREP_WAITS=%llu\n",o,c,f,d,w);ck(fusions()==f,"prepared only, no synchronous fusion");}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");baseline();module("/rust_ntfs.ko");
#if defined(Q_PREP_RECOVER_PRIOR) || defined(Q_PREP_RECOVER_NEW) || defined(Q_PREP_RECOVER_SUFFIX)
 #ifdef Q_PREP_RECOVER_SUFFIX
 pattern(NREQ,2);
 #elif defined(Q_PREP_RECOVER_NEW)
 pattern(NREQ,1);
 #else
 pattern(NREQ,0);
 #endif
 apply_expected(NREQ);ck(!mount("/dev/vda","/mnt","rustntfs",0,NO_FUSE),"ordinary packed recovery of prepared publication, policies off");verify_paths();ck(!umount("/mnt"),"clean recovery unmount");native();stop(1);
#elif defined(Q_PREP_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON MULTI QUEUE ",experimental_redo_packed_prepared_fuse")<0&&errno==EINVAL,"prepared requires explicit fuse policy");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit prepared fusion init");ck(mount("/dev/vda","/mnt2","rustntfs",0,SYNC_FUSE)<0&&errno==EBUSY,"same SB requires matching prepared policy");
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical prepared reattach");ck(!umount("/mnt2"),"second mount clean");
 ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"prepared online reconfigure refused");verify_paths();ck(!umount("/mnt"),"clean option seed");prepared_stats(0,0,0);native();stop(1);
#elif defined(Q_PREP_CLEAN)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"actual normal bounded prepared policy");open_set(NREQ);
 for(int step=0;step<ROUNDS;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ);verify_paths();}
 close_set(NREQ);ck(!umount("/mnt"),"complete durable prepared drain");prepared_stats(1,-1,0);ck(!quiet_kmsg("RNTFS_TEST_PREPARED_FUSION_READY"),"normal no test offer marker");native();stop(1);
#else
 #if defined(Q_PREP_FULL_WAIT) || defined(Q_PREP_FULL_FAIL)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"maximum private packed pool, explicit prepared fusion");
 #else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"prepared clean packed anchor");
 #endif
 open_set(NREQ);trace_start();launch(NREQ,0);ack_all(NREQ);apply_expected(NREQ);verify_paths();printf("PREP_PRIOR_ACK=%d\n",NREQ);
 #if defined(Q_PREP_SUFFIX_CUT) || defined(Q_PREP_FULL_FAIL)
 wait_kmsg("RNTFS_REDO_TEST_SNAPSHOT_DELAY");
 #else
 wait_kmsg("RNTFS_TEST_PREPARED_FUSION_READY");
 #endif
 #if defined(Q_PREP_CLOSE) || defined(Q_PREP_TIMEOUT)
 #ifdef Q_PREP_TIMEOUT
 wait_kmsg("RNTFS_REDO_MERGED_FIRST_RETIRE");
 #endif
 close_set(NREQ);ck(!umount("/mnt"),"unclaimed READY terminates with ordinary stable retirement");trace_end("PREP_TRACE");prepared_stats(1,0,0);native();stop(1);
 #elif defined(Q_PREP_FULL_WAIT)
 launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ);verify_paths();close_set(NREQ);ck(!umount("/mnt"),"old-full offer timeout then ordinary exact next ACK");trace_end("PREP_TRACE");prepared_stats(1,0,1);native();stop(1);
 #elif defined(Q_PREP_FULL_FAIL)
 launch(NREQ,1);eio_all(NREQ);ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"capacity waiter error latch");close_set(NREQ);ck(!umount("/mnt"),"terminal private unmount without false retirement");trace_end("PREP_TRACE");prepared_stats(0,0,1);cut();
 #elif defined(Q_PREP_SUFFIX_CUT)
 launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ);verify_paths();ck(!quiet_kmsg("RNTFS_REDO_PACKED_PREPARED_FIRST_FUSE"),"second epoch ACKed ordinary while first HOME in flight");printf("PREP_SUFFIX_ACK=%d\n",NREQ);
 wait_kmsg("RNTFS_TEST_PREPARED_FUSION_READY");launch(NREQ,2);ack_all(NREQ);apply_expected(NREQ);verify_paths();ck(quiet_kmsg("RNTFS_REDO_PACKED_PREPARED_FIRST_FUSE"),"third epoch actually claimed prepared prefix");printf("PREP_NEW_ACK=%d\n",NREQ);trace_end("PREP_TRACE");cut();
 #elif defined(Q_PREP_FAIL)
 launch(NREQ,1);eio_all(NREQ);ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"prepared claim failure terminal fences");trace_end("PREP_TRACE");close_set(NREQ);ck(!umount("/mnt"),"terminal prepared claim unmount");prepared_stats(1,1,0);cut();
 #else
 launch(NREQ,1);ack_all(NREQ);apply_expected(NREQ);verify_paths();ck(quiet_kmsg("RNTFS_REDO_PACKED_PREPARED_FIRST_FUSE"),"actual prepared prefix publication completed");printf("PREP_NEW_ACK=%d\n",NREQ);trace_end("PREP_TRACE");cut();
 #endif
#endif
}
