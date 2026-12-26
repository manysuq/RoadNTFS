/* SPDX-License-Identifier: GPL-2.0-only */
/* Warm remount recovery persistence barrier. Disposable guest PID1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <linux/fs.h>
#include <sys/ioctl.h>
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
#ifdef RG_LOG_BIO
#define RG_BIO_OPTIONS ",experimental_redo_log_bio"
#else
#define RG_BIO_OPTIONS ""
#endif
#define LIVE "experimental_redo_async,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint" RG_BIO_OPTIONS
#define INIT "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_group_commit"
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],actual[SIZE],pa[PART],pb[PART];
static void stop(int good){printf("REPLAY_GUARD_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++)expected[i]=(unsigned char)((i*17+9)%251+1);}
static void __attribute__((unused)) pattern(int step){for(size_t i=0;i<PART;i++){pa[i]=(unsigned char)((i*29+17+step*13)%251+1);pb[i]=(unsigned char)((i*37+41+step*17)%251+1);}}
static void __attribute__((unused)) apply_expected(void){memcpy(expected,pa,PART);memcpy(expected+LAST,pb,PART);}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) verify_path(void){int fd=open(path,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after epoch recovery/drain");verify_path();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("REPLAY_GUARD_CUT_READY");fflush(stdout);usleep(10000);}}
static int __attribute__((unused)) has_kmsg(const char *needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open guest kmsg");char line[4096];ssize_t n;int found=0;while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *hit=strstr(line,needle);if(hit){found=1;printf("KMSG: %s\n",hit);}}close(fd);return found;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;};
static void __attribute__((unused)) *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->fs=q->sync=-2;if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}return NULL;}
static void __attribute__((unused)) pair(int a,int b,off_t second,struct req*q,struct req*r){pthread_t t,u;pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,3),"two original synchronous callers barrier");*q=(struct req){.fd=a,.off=0,.data=pa,.bar=&bar};*r=(struct req){.fd=b,.off=second,.data=pb,.bar=&bar};ck(!pthread_create(&t,NULL,writer,q)&&!pthread_create(&u,NULL,writer,r),"launch two original writers distinct FDs");int x=pthread_barrier_wait(&bar);ck(x==0||x==PTHREAD_BARRIER_SERIAL_THREAD,"release synchronous pair");ck(!pthread_join(t,NULL)&&!pthread_join(u,NULL),"both calls joined");pthread_barrier_destroy(&bar);printf("PAIR_RC_A=%zd errno=%d fsync=%d syncfs=%d\nPAIR_RC_B=%zd errno=%d fsync=%d syncfs=%d\n",q->rc,q->err,q->fs,q->sync,r->rc,r->err,r->fs,r->sync);}
static void __attribute__((unused)) both_ack(const struct req*a,const struct req*b){ck(a->rc==PART&&b->rc==PART&&!a->fs&&!a->sync&&!b->fs&&!b->sync,"both actual pwrite and durable fences ACK");}
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL),"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");puts("EPOCH_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);puts("EPOCH_TRACE_END");}

int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
    if(getpid()!=1)return 125;
    mkdir("/dev",0755);mkdir("/mnt",0755);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");
    module("/rust_ntfs.ko");baseline();
#ifdef RG_RECOVER_FLUSH_FAIL
    /* QEMU may coalesce backend flush on a newly opened, unchanged
     * image even though guest receives successful FF completion. Mark
     * this exact disposable fixture's known ordinary sentinel write
     * generation without changing ANY logical bytes. No filesystem
     * mounted yet, PID1 guard above, fixed 64MiB synthetic geometry,
     * /occupied.bin one full block LCN8768 verified by host oracle.
     * This is not a production path or arbitrary raw write tool. */
    unsigned char sentinel[B] __attribute__((aligned(B)));
    int raw=open("/dev/vda",O_RDWR|O_DIRECT);uint64_t size=0;
    struct stat rawst;
    ck(raw>=0&&!fstat(raw,&rawst)&&S_ISBLK(rawst.st_mode)&&
       !ioctl(raw,BLKGETSIZE64,&size)&&size==64ULL*1024*1024,"exact private guest 64MiB fixture");
    ck(pread(raw,sentinel,B,8768LL*B)==B,"read known sentinel block before mount");
    int exact_sentinel=1;
    for(size_t i=0;i<B;i++){if(sentinel[i]!=0x4f)exact_sentinel=0;}
    ck(exact_sentinel,"exact sentinel payload");
    ck(pwrite(raw,sentinel,B,8768LL*B)==B,"identical sentinel write, no logical byte change");
    close(raw);
    trace_start();
    int rc=mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit"), e=errno;
    trace_end();
    ck(rc<0&&e==EIO,"verified pending replay preflush EIO, mount refused");
    cut();
#else
    ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit"),"existing initialized v3 mount");
    int a=open(path,O_RDWR|O_DSYNC),b=open(path,O_RDWR|O_DSYNC);
    ck(a>=0&&b>=0&&a!=b,"two original sync FDs");verify_fd(a);
    struct req x,y;pattern(0);pair(a,b,LAST,&x,&y);
    ck(x.rc<0&&y.rc<0&&x.err==EIO&&y.err==EIO,"both callers EIO after ambiguous commit");
    ck(has_kmsg("RNTFS_EPOCH_GROUP_FAILED members=2")&&!has_kmsg("RNTFS_EPOCH_GROUP_COMMITTED"),"actual failed two-member certificate");
#ifdef RG_LOG_BIO
    ck(has_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=1 blocks=9")&&has_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=2 blocks=9"),"both actual direct payload BIO completions before ambiguous cert");
#endif
    close(a);close(b);
    ck(!umount("/mnt"),"unmount latched failed writer, same live block device");
    trace_start();
    int rc=mount("/dev/vda","/mnt","rustntfs",0,LIVE ",experimental_group_commit"),e=errno; (void)e;
    trace_end();
#ifdef RG_WARM_HOME_FAIL
    ck(rc<0&&e==EIO,"warm recovery after durable replay barrier, home WRITE EIO");
    cut();
#else
    ck(!rc,"warm remount succeeded without reboot");
    apply_expected();verify_path();
    ck(!umount("/mnt"),"clean recovered volume unmount");
    native();stop(1);
#endif
#endif
}
