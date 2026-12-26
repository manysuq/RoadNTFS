/* SPDX-License-Identifier: GPL-2.0-only */
/* A2 v3 different ordinary owner pair proof. Disposable guest PID1 only. */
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
#define PART (8*B)
#define LAST (SIZE-PART)
#define LIVE "experimental_redo_async,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"
#define INIT "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit"
#ifdef MOWN_LOG_BIO
#define MOWN_BIO_OPTIONS ",experimental_redo_log_bio"
#else
#define MOWN_BIO_OPTIONS ""
#endif
#define MULTI ",experimental_redo_epoch_multiowner" MOWN_BIO_OPTIONS
#ifdef MOWN_BUNDLE
#define BUNDLE ",experimental_redo_epoch_bundle"
#else
#define BUNDLE ""
#endif
static const char *path_a="/mnt/frag-write.bin", *path_b="/mnt/second-write.bin";
static unsigned char expected_a[SIZE],expected_b[SIZE],actual[SIZE],pa[PART],pb[PART],pc[PART],pd[PART];
static void stop(int good){printf("REDO_MULTIOWNER_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected_a[i]=(unsigned char)((i*17+9)%251+1);expected_b[i]=(unsigned char)((i*23+89)%251+1);}}
static void __attribute__((unused)) pattern(int step){for(size_t i=0;i<PART;i++){pa[i]=(unsigned char)((i*29+17+step*13)%251+1);pb[i]=(unsigned char)((i*37+41+step*17)%251+1);}}
static void __attribute__((unused)) apply_expected(int reverse){memcpy(expected_a,reverse?pb:pa,PART);memcpy(expected_b,reverse?pa:pb,PART);}
static void verify_fd(int fd,const unsigned char *expected){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) verify_paths(void){int a=open(path_a,O_RDONLY),b=open(path_b,O_RDONLY);struct stat sa,sb;ck(a>=0&&b>=0&&!fstat(a,&sa)&&!fstat(b,&sb)&&sa.st_ino!=sb.st_ino,"distinct native owner files");verify_fd(a,expected_a);verify_fd(b,expected_b);close(a);close(b);}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after epoch recovery/drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_MULTIOWNER_CUT_READY");fflush(stdout);usleep(10000);}}
static int __attribute__((unused)) has_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,needle);if(hit){found=1;printf("KMSG: %s\n",hit);}}close(fd);return found;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;};
static void __attribute__((unused)) *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->fs=q->sync=-2;if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}return NULL;}
static void __attribute__((unused)) pair(int a,int b,off_t second,struct req*q,struct req*r){pthread_t t,u;pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,3),"two original synchronous callers barrier");*q=(struct req){.fd=a,.off=0,.data=pa,.bar=&bar};*r=(struct req){.fd=b,.off=second,.data=pb,.bar=&bar};ck(!pthread_create(&t,NULL,writer,q)&&!pthread_create(&u,NULL,writer,r),"launch two original writers distinct FDs");int x=pthread_barrier_wait(&bar);ck(x==0||x==PTHREAD_BARRIER_SERIAL_THREAD,"release synchronous pair");ck(!pthread_join(t,NULL)&&!pthread_join(u,NULL),"both calls joined");pthread_barrier_destroy(&bar);printf("PAIR_RC_A=%zd errno=%d fsync=%d syncfs=%d\nPAIR_RC_B=%zd errno=%d fsync=%d syncfs=%d\n",q->rc,q->err,q->fs,q->sync,r->rc,r->err,r->fs,r->sync);}
static void __attribute__((unused)) both_ack(const struct req*a,const struct req*b){ck(a->rc==PART&&b->rc==PART&&!a->fs&&!a->sync&&!b->fs&&!b->sync,"both actual pwrite and durable fences ACK");}
#if defined(MOWN_POSTFLUSH_FAIL)
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL),"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");puts("EPOCH_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);puts("EPOCH_TRACE_END");}
#endif

static void __attribute__((unused)) stress_four(int a,int b,int step) {
    pthread_t ts[4];pthread_barrier_t bar;struct req q[4];
    pattern(step);
    for(size_t i=0;i<PART;i++){pc[i]=(unsigned char)((i*11+step*19+37)%251+1);pd[i]=(unsigned char)((i*7+step*23+59)%251+1);}
    ck(!pthread_barrier_init(&bar,NULL,5),"four concurrent ordinary requests");
    q[0]=(struct req){.fd=a,.off=0,.data=pa,.bar=&bar};
    q[1]=(struct req){.fd=b,.off=0,.data=pb,.bar=&bar};
    q[2]=(struct req){.fd=a,.off=LAST,.data=pc,.bar=&bar};
    q[3]=(struct req){.fd=b,.off=LAST,.data=pd,.bar=&bar};
    // Reverse creation order on alternating rounds; actual rendezvous
    // may select any two compatible requests. All ranges disjoint by owner.
    for(int n=0;n<4;n++){int i=step&1?3-n:n;ck(!pthread_create(&ts[i],NULL,writer,&q[i]),"launch original concurrent writer");}
    int r=pthread_barrier_wait(&bar);ck(r==0||r==PTHREAD_BARRIER_SERIAL_THREAD,"release four-call barrier");
    for(int i=0;i<4;i++){ck(!pthread_join(ts[i],NULL),"join actual caller");ck(q[i].rc==PART&&!q[i].fs&&!q[i].sync,"whole caller durable ACK");}
    pthread_barrier_destroy(&bar);
    memcpy(expected_a,pa,PART);memcpy(expected_b,pb,PART);memcpy(expected_a+LAST,pc,PART);memcpy(expected_b+LAST,pd,PART);
    verify_fd(a,expected_a);verify_fd(b,expected_b);
}
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
    if(getpid()!=1)return 125;
    mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");
    baseline();
#ifdef MOWN_PREP
    module("/ntfs3.ko");
    ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native seed preparation");
    int a=open(path_a,O_RDONLY);ck(a>=0,"original native target");verify_fd(a,expected_a);close(a);
    int b=open(path_b,O_WRONLY|O_CREAT|O_EXCL,0600);ck(b>=0,"native create second ordinary file");
    ck(pwrite(b,expected_b,SIZE,0)==SIZE&&!fsync(b)&&!syncfs(b),"native exact allocated initialized second DATA");close(b);
    verify_paths();ck(!umount("/mnt"),"native seed clean");stop(1);
#else
    module("/rust_ntfs.ko");
#if defined(MOWN_RECOVER_NEW) || defined(MOWN_RECOVER_OLD)
    // New A2 reader recovers generalized v3 epoch even with A1-only
    // admission policy. Old A1 binary rejects pending cross-owner groups.
    ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit"),"explicit v3 recovery, multiowner admission disabled");
# ifdef MOWN_RECOVER_NEW
    pattern(0);apply_expected(0);
# endif
    verify_paths();ck(!umount("/mnt"),"clean recovered volume");native();stop(1);
#elif defined(MOWN_OPTIONS)
    ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_group_commit" MULTI)<0,"A2 requires epoch format");
    ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_epoch" MULTI)<0,"A2 requires group policy");
    ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT MULTI BUNDLE),"explicit A2 multiowner initialization");
    ck(mount("/dev/vda","/mnt2","rustntfs",0,LIVE ",experimental_group_commit" BUNDLE)<0&&errno==EBUSY,"same superblock refuses differing A2 admission");
#ifdef MOWN_BUNDLE
    ck(mount("/dev/vda","/mnt2","rustntfs",0,LIVE ",experimental_group_commit" MULTI)<0&&errno==EBUSY,"same superblock refuses differing payload bundle");
    ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE ",experimental_group_commit" MULTI BUNDLE),"same A2 plus bundle reattach");ck(!umount("/mnt2"),"second mount clean");
#endif
    ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE ",experimental_group_commit" MULTI BUNDLE)<0,"A2 online reconfigure refused");
    verify_paths();ck(!umount("/mnt"),"clean option seed");native();stop(1);
#else
# if defined(MOWN_POSTFLUSH_FAIL) || defined(MOWN_TAIL_FAIL) || defined(MOWN_WORKER_FAIL) || defined(MOWN_CLEAN) || defined(MOWN_STRESS)
    ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit" MULTI BUNDLE),"existing A2 clean group anchor");
# elif defined(MOWN_CONTROL)
    ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT BUNDLE),"A1 admission only control");
# else
    ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT MULTI BUNDLE),"explicit A2 group initialize");
# endif
    int a=open(path_a,O_RDWR|O_DSYNC),b=open(path_b,O_RDWR|O_DSYNC);
    struct stat sa,sb;ck(a>=0&&b>=0&&!fstat(a,&sa)&&!fstat(b,&sb)&&sa.st_ino!=sb.st_ino,"distinct ordinary live owner O_DSYNC FDs");
    verify_fd(a,expected_a);verify_fd(b,expected_b);struct req x,y;
# ifdef MOWN_CLEAN
    for(int i=0;i<16;i++){pattern(i);int reverse=i&1;pair(reverse?b:a,reverse?a:b,0,&x,&y);both_ack(&x,&y);apply_expected(reverse);verify_fd(a,expected_a);verify_fd(b,expected_b);}
    ck(has_kmsg("RNTFS_EPOCH_MULTIOWNER_COMMITTED"),"actual multiowner wrap group");
    close(a);close(b);ck(!umount("/mnt"),"multiowner wrap clean drain");
    ck(has_kmsg("RNTFS_REDO_EPOCH_MULTIOWNER groups="),"multiowner numeric stats");
#ifdef MOWN_BUNDLE
    ck(has_kmsg("RNTFS_REDO_EPOCH groups="),"actual epoch group total");ck(has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles="),"actual payload bundle total");
#endif
    native();stop(1);
# elif defined(MOWN_STRESS)
    for(int i=0;i<8;i++)stress_four(a,b,i);
    ck(has_kmsg("RNTFS_EPOCH_MULTIOWNER_COMMITTED"),"actual cross-owner group during four-call stress");
    close(a);close(b);ck(!umount("/mnt"),"multiowner stress clean drain");
    ck(has_kmsg("RNTFS_REDO_EPOCH_MULTIOWNER groups="),"multiowner numeric stats");
#ifdef MOWN_BUNDLE
    ck(has_kmsg("RNTFS_REDO_EPOCH groups="),"actual epoch group total");ck(has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles="),"actual payload bundle total");
#endif
    native();stop(1);
# elif defined(MOWN_CONTROL)
    pattern(0);pair(a,b,0,&x,&y);both_ack(&x,&y);apply_expected(0);
    ck(!has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED"),"A1 default distinct owners not grouped");
    verify_fd(a,expected_a);verify_fd(b,expected_b);close(a);close(b);
    ck(!umount("/mnt"),"admission control final drain");
#ifdef MOWN_BUNDLE
    ck(has_kmsg("RNTFS_REDO_EPOCH_BUNDLE bundles=0 large=0"),"flag-off crossowner no bundle");
#endif
    native();stop(1);
# elif defined(MOWN_PAYLOAD_FAIL) || defined(MOWN_MARKER_FAIL) || defined(MOWN_POSTFLUSH_FAIL)
    pattern(0);
#  ifdef MOWN_POSTFLUSH_FAIL
    trace_start();
#  endif
    pair(a,b,0,&x,&y);
#  ifdef MOWN_POSTFLUSH_FAIL
    trace_end();
#  endif
    ck(x.rc<0&&y.rc<0&&x.err==EIO&&y.err==EIO,"both owner callers EIO no split fallback");
    ck(!has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED")&&has_kmsg("RNTFS_EPOCH_GROUP_FAILED members=2"),"actual multiowner group attempt failed");
    ck(fsync(a)<0&&errno==EIO&&fsync(b)<0&&errno==EIO,"both owner fences latch");
    ck(syncfs(a)<0&&errno==EIO,"mount fence latch");
    ck(pread(a,actual,B,0)<0&&errno==EIO&&pread(b,actual,B,0)<0&&errno==EIO,"both owner reads latch");
    cut();
# elif defined(MOWN_WORKER_FAIL) || defined(MOWN_TAIL_FAIL)
    pattern(0);pair(a,b,0,&x,&y);both_ack(&x,&y);
    ck(has_kmsg("RNTFS_EPOCH_MULTIOWNER_COMMITTED"),"actual multiowner durable group before background fault");
    int failed=0;for(int i=0;i<100;i++){usleep(20000);if(fsync(a)<0){failed=errno==EIO;break;}}
    ck(failed,"background checkpoint EIO after both ACK");
    ck(fsync(b)<0&&errno==EIO&&syncfs(a)<0&&errno==EIO,"both owner and mount fences latch");
    cut();
# else
    pattern(0);pair(a,b,0,&x,&y);both_ack(&x,&y);
    ck(has_kmsg("RNTFS_EPOCH_MULTIOWNER_COMMITTED"),"actual distinct-owner epoch same logical range");
#ifdef MOWN_LOG_BIO
    ck(has_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=1 blocks=9")&&has_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=2 blocks=9"),"both actual member direct log BIO completions before one cert");
#endif
    apply_expected(0);verify_fd(a,expected_a);verify_fd(b,expected_b);cut();
# endif
#endif
#endif
}
