/* SPDX-License-Identifier: GPL-2.0-only */
/* Wide32 strict group capacity private guest proof. Never run outside guest PID1. */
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
#define Q_MULTIBIO 1
#define OLD_LOG ((2+8*34)*B)
#define WIDE_LOG ((2+32*34)*B)
#define WIDE ",experimental_redo_epoch_wide32"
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
#define PART B
#define ROUNDS 16
#endif
#endif
#define USERS 8
#define PRESSURE 24
#define COMMON_BASE WIDE ",experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit"
#ifdef Q_MULTIBIO
#define COMMON COMMON_BASE ",experimental_redo_log_bio,experimental_redo_log_bio_multi"
#else
#define COMMON COMMON_BASE ",experimental_redo_epoch_bundle"
#endif
#ifdef Q_MULTI
#define MULTI ",experimental_redo_epoch_multiowner"
#else
#define MULTI ""
#endif
#define QUEUE ",experimental_redo_epoch_queue"
#define INIT "experimental_redo_async_init" COMMON MULTI QUEUE
#define LIVE "experimental_redo_async" COMMON MULTI QUEUE
static const char *names[2]={"/mnt/frag-write.bin","/mnt/second-write.bin"};
static unsigned char expected[2][SIZE],actual[SIZE],bytes[PRESSURE][PART];
static void stop(int good){printf("REDO_EPOCH_QUEUE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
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
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_EPOCH_QUEUE_CUT_READY");fflush(stdout);usleep(10000);}}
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
static void __attribute__((unused)) stats(void){ck(has_kmsg("RNTFS_REDO_WIDE slots=32 trigger=16"),"actual wide ring and pending peak");ck(has_kmsg("RNTFS_REDO_EPOCH_QUEUE h1="),"actual queue histogram and bounded ticket stats");ck(has_kmsg("RNTFS_REDO_EPOCH groups="),"actual durable group counters");
#ifdef Q_MULTIBIO
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO epochs="),"actual multi-span direct completion counters");ck(!has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles="),"no legacy bounded bundle");
#else
 ck(has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles="),"actual bundle counters");
#endif
#ifdef Q_MULTI
 ck(has_kmsg("RNTFS_REDO_EPOCH_MULTIOWNER groups="),"actual distinct-owner groups");
#endif
}
#if defined(Q_POSTFLUSH_FAIL)
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL),"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");puts("QUEUE_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);puts("QUEUE_TRACE_END");}
#endif
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");baseline();
#ifdef Q_PREP
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native private wide anchor prep");verify_paths();
 const char *j="/mnt/.rustntfs-journal";int fd=open(j,O_RDONLY);struct stat st;ck(fd>=0&&!fstat(fd,&st)&&st.st_size==OLD_LOG&&st.st_blocks==OLD_LOG/512,"exact old private anchor geometry");
 unsigned char page[B];for(int i=0;i<OLD_LOG/B;i++){ck(read(fd,page,B)==B,"read old anchor block");for(int k=0;k<B;k++)if(page[k])stop(0);}close(fd);
 ck(!unlink(j),"remove exact zero old private anchor only");fd=open(j,O_CREAT|O_EXCL|O_WRONLY,0600);ck(fd>=0,"new private anchor");static unsigned char zeros[WIDE_LOG];
 ck(write(fd,zeros,sizeof(zeros))==sizeof(zeros)&&!fsync(fd)&&!syncfs(fd),"durably initialize exact 1090-block zero anchor");ck(!fstat(fd,&st)&&st.st_size==WIDE_LOG&&st.st_blocks==WIDE_LOG/512,"exact wide allocated size");close(fd);
 verify_paths();ck(!umount("/mnt"),"native prep clean");ck(!syscall(SYS_delete_module,"ntfs3",0),"native prep unload");stop(1);
#endif
 module("/rust_ntfs.ko");
#ifdef Q_NARROW_REFUSE
 ck(mount("/dev/vda","/mnt","rustntfs",0,INIT)<0&&errno==EOPNOTSUPP,"narrow geometry explicitly refused");stop(1);
#elif defined(Q_RECOVER_NEW) || defined(Q_RECOVER_OLD) || defined(Q_FULL_RECOVER)
#if defined(Q_RECOVER_NEW) || defined(Q_FULL_RECOVER)
#ifdef Q_FULL_RECOVER
 pattern(USERS,3);
#else
 pattern(USERS,0);
#endif
 apply_expected(USERS);
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async,experimental_redo_epoch" WIDE),"wide recovery with queue/vector admission off");verify_paths();ck(!umount("/mnt"),"clean recovery unmount");native();stop(1);
#elif defined(Q_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch")<0&&errno==EINVAL,"wide-only build requires explicit option");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" WIDE)<0&&errno==EINVAL,"wide option requires epoch and async");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_group_commit" QUEUE)<0&&errno==EINVAL,"queue requires epoch");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch" QUEUE)<0&&errno==EINVAL,"queue requires static group");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch,experimental_group_adaptive" QUEUE)<0&&errno==EINVAL,"queue not adaptive pair policy");
#ifdef Q_MULTIBIO
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON_BASE ",experimental_redo_log_bio_multi" QUEUE)<0&&errno==EINVAL,"vector requires direct log BIO");
 ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_redo_epoch_bundle")<0&&errno==EINVAL,"vector excludes bounded bundle");
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit queue init");
#ifdef Q_MULTIBIO
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_redo_async" COMMON_BASE ",experimental_redo_log_bio" MULTI QUEUE)<0&&errno==EBUSY,"same SB requires matching vector option");
#endif
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_redo_async" COMMON MULTI)<0&&errno==EBUSY,"live queue option mismatch refused");
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical queue reattach");ck(!umount("/mnt2"),"second mount clean");
 ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"queue online reconfigure refused");verify_paths();ck(!umount("/mnt"),"clean option seed");native();stop(1);
#else
#if defined(Q_POSTFLUSH_FAIL) || defined(Q_WORKER_FAIL) || defined(Q_TAIL_FAIL) || defined(Q_FULL_FAIL)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing clean queue anchor");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit queue init");
#endif
#if defined(Q_FILL) || defined(Q_FULL_CUT) || defined(Q_FULL_FAIL)
 open_set(USERS);
 for(int step=0;step<4;step++){launch(USERS,step);ack_all(USERS);apply_expected(USERS);verify_paths();}
 ck(has_kmsg("RNTFS_REDO_TEST_WIDE_DELAY"),"test-only immutable wide prefix delayed");
#ifdef Q_FULL_CUT
 cut();
#elif defined(Q_FULL_FAIL)
 launch(USERS,4);eio_all(USERS);ck(has_kmsg("RNTFS_REDO_TEST_WIDE_WAIT members=8"),"actual whole epoch waits for occupied wide ring");ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"wide worker failure wakes and latches");cut();
#else
 launch(USERS,4);ack_all(USERS);apply_expected(USERS);verify_paths();ck(has_kmsg("RNTFS_REDO_TEST_WIDE_WAIT members=8"),"actual fifth epoch waited for durable whole prefix retirement");close_set(USERS);ck(!umount("/mnt"),"wide clean after full ring pressure");stats();native();stop(1);
#endif
#elif defined(Q_CONTROL) || defined(Q_SERIAL)
 int n=
#ifdef Q_CONTROL
 2;
#else
 1;
#endif
 open_set(n);launch(n,0);ack_all(n);
#ifdef Q_CONTROL
 ck(pread(qs[0].fd,actual,SIZE,0)==SIZE,"overlap final read");ck((!memcmp(actual,bytes[0],PART)||!memcmp(actual,bytes[1],PART))&&!memcmp(actual+PART,expected[0]+PART,SIZE-PART),"overlap whole singleton final");memcpy(expected[0],actual,SIZE);
#else
 apply_expected(n);
#endif
 close_set(n);ck(!umount("/mnt"),"control durable drain");stats();native();stop(1);
#elif defined(Q_CLEAN) || defined(Q_LARGE) || defined(Q_MULTI_CLEAN)
 open_set(USERS);for(int step=0;step<ROUNDS;step++){launch(USERS,step);ack_all(USERS);apply_expected(USERS);verify_paths();}
 close_set(USERS);ck(!umount("/mnt"),"queue repeated clean durable drain");stats();native();stop(1);
#elif defined(Q_PAYLOAD_FAIL) || defined(Q_MARKER_FAIL) || defined(Q_POSTFLUSH_FAIL)
 open_set(USERS);
#ifdef Q_POSTFLUSH_FAIL
 trace_start();
#endif
 launch(USERS,0);
#ifdef Q_POSTFLUSH_FAIL
 trace_end();
#endif
 eio_all(USERS);
#ifdef Q_MULTIBIO
# ifdef Q_PAYLOAD_FAIL
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO_FAILED spans=8 blocks=16"),"actual whole multi-span completion error");
# else
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=16"),"all eight direct payload spans completed before certificate failure");
# endif
#endif
 ck(has_kmsg("RNTFS_TEST_EPOCH_QUEUE_DELAY")&&has_kmsg("RNTFS_EPOCH_QUEUE_FAILED members=8"),"actual full eight member group failed");
 ck(fsync(qs[0].fd)<0&&errno==EIO&&syncfs(qs[0].fd)<0&&errno==EIO,"terminal fences latch");ck(pread(qs[0].fd,actual,B,0)<0&&errno==EIO,"terminal read latch");cut();
#elif defined(Q_WORKER_FAIL) || defined(Q_TAIL_FAIL)
 open_set(USERS);launch(USERS,0);ack_all(USERS);ck(has_kmsg("RNTFS_EPOCH_QUEUE_COMMITTED members=8"),"actual eight-member durable group");
#ifdef Q_MULTIBIO
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=16"),"eight actual direct log spans");
#endif
 int failed=0;for(int i=0;i<100;i++){usleep(20000);if(fsync(qs[0].fd)<0){failed=errno==EIO;break;}}
 ck(failed,"background failure after all ACK");ck(syncfs(qs[0].fd)<0&&errno==EIO,"terminal mount fence");cut();
#else
 open_set(USERS);launch(USERS,0);ack_all(USERS);ck(has_kmsg("RNTFS_TEST_EPOCH_QUEUE_DELAY")&&has_kmsg("RNTFS_EPOCH_QUEUE_COMMITTED members=8"),"actual eight-member durable cert before home delay");
#ifdef Q_MULTIBIO
# ifdef Q_MAX
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=264"),"eight actual maximum33-page log spans");
# else
 ck(has_kmsg("RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=16"),"eight actual direct log spans");
# endif
#endif
 apply_expected(USERS);verify_paths();cut();
#endif
#endif
}
