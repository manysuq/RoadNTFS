/* SPDX-License-Identifier: GPL-2.0-only */
/* Packed full-pool completion proof, confined to disposable guest PID1. */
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
#ifdef Q_POOL_SERIAL
#define PART (32*B)
#else
#define PART B
#endif
#define ROUNDS 18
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
#ifdef Q_POOL_SERIAL
#define QUEUE ""
#else
#define QUEUE ",experimental_redo_epoch_queue"
#endif
#define INIT "experimental_redo_async_init" COMMON MULTI QUEUE ",experimental_redo_packed_payload_batch"
#define LIVE "experimental_redo_async" COMMON MULTI QUEUE ",experimental_redo_packed_payload_batch"
#define NO_BATCH "experimental_redo_async" COMMON MULTI QUEUE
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
#elif defined(Q_POOL_SERIAL)
 return 0;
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

#ifdef Q_POOL_SERIAL
#define NREQ 1
#else
#define NREQ USERS
#endif
static void __attribute__((unused)) pool_stats(unsigned long long calls,unsigned long long blocks,unsigned long long wraps,unsigned long long failed){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual packed pool stats");char line[4096];ssize_t n;unsigned long long c=0,b=0,w=0,f=0;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,"RNTFS_REDO_PACKED_POOL_BATCH calls=");if(hit){ck(sscanf(hit,"RNTFS_REDO_PACKED_POOL_BATCH calls=%llu blocks=%llu wraps=%llu failed=%llu",&c,&b,&w,&f)==4,"actual full-pool completion stats");found++;printf("KMSG: %s\n",hit);}}close(fd);ck(found==1&&c==calls&&b==blocks&&w==wraps&&f==failed,"exact pool completion calls/blocks/wraps/errors");printf("POOL_CALLS=%llu\nPOOL_BLOCKS=%llu\nPOOL_WRAPS=%llu\nPOOL_FAILED=%llu\n",c,b,w,f);}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");baseline();module("/rust_ntfs.ko");
#if defined(Q_POOL_RECOVER_OLD) || defined(Q_POOL_RECOVER_NEW) || defined(Q_POOL_RECOVER_WRAP_PRIOR) || defined(Q_POOL_RECOVER_WRAP_NEW)
 #ifdef Q_POOL_RECOVER_NEW
 pattern(NREQ,0);apply_expected(NREQ);
 #elif defined(Q_POOL_RECOVER_WRAP_PRIOR)
 pattern(NREQ,6);apply_expected(NREQ);
 #elif defined(Q_POOL_RECOVER_WRAP_NEW)
 pattern(NREQ,7);apply_expected(NREQ);
 #endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,NO_BATCH),"ordinary packed recovery of batch payload, flag off");verify_paths();ck(!umount("/mnt"),"clean recovery unmount");native();stop(1);
#elif defined(Q_POOL_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_packed_payload_batch")<0,"pool batch requires packed format");ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit packed full-pool completion init");ck(mount("/dev/vda","/mnt2","rustntfs",0,NO_BATCH)<0&&errno==EBUSY,"same SB requires matching batch policy");ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical batch reattach");ck(!umount("/mnt2"),"second mount clean");ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"pool online reconfigure refused");verify_paths();ck(!umount("/mnt"),"clean option seed");pool_stats(0,0,0,0);native();stop(1);
#elif defined(Q_POOL_NORMAL) || defined(Q_POOL_WRAP_PREP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"ordinary packed payload33 completion policy");open_set(NREQ);
 #ifdef Q_POOL_WRAP_PREP
 int loops=7;
 #else
 int loops=18;
 #endif
 for(int step=0;step<loops;step++){launch(NREQ,step);ack_all(NREQ);apply_expected(NREQ);verify_paths();}
 close_set(NREQ);ck(!umount("/mnt"),"actual ordinary complete drain");pool_stats((unsigned)loops,(unsigned)loops*33,loops==7?0:2,0);native();stop(1);
#else
 #if defined(Q_POOL_WRAP_CUT) || defined(Q_POOL_WRAP_FAIL) || defined(Q_POOL_WRAP_POSTFLUSH)
 pattern(NREQ,6);apply_expected(NREQ);ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing clean absolute cursor231");int step=7;unsigned long long count=33,wrap=1;
 #else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"exact private packed pool batch");int step=0;unsigned long long count=PART==32*B?258:33,wrap=0;
 #endif
 open_set(NREQ);trace_start();launch(NREQ,step);trace_end("POOL_TRACE");
 #if defined(Q_POOL_MAX_FAIL) || defined(Q_POOL_WRAP_FAIL) || defined(Q_POOL_WRAP_POSTFLUSH)
 eio_all(NREQ);ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"terminal fences latch after exact pool attempt");close_set(NREQ);ck(!umount("/mnt"),"terminal pool unmount no false retirement");
 #ifdef Q_POOL_WRAP_POSTFLUSH
 pool_stats(1,count,wrap,0);
 #else
 pool_stats(1,count,wrap,1);
 #endif
 cut();
 #else
 ack_all(NREQ);apply_expected(NREQ);verify_paths();ck(has_kmsg("RNTFS_REDO_PACKED_POOL_BATCH_FIRST"),"actual full-pool completion callback");printf("POOL_ACK=%d\n",NREQ);cut();
 #endif
#endif
}
