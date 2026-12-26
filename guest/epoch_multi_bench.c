/* SPDX-License-Identifier: GPL-2.0-only */
/* Matched distinct-owner two-caller durable benchmark; guest PID1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#define PART (8*B)
#define LAST (SIZE-PART)
#define REPEAT 16
#define BASE "experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"
static const char *path_a="/mnt/frag-write.bin", *path_b="/mnt/second-write.bin";
static unsigned char expected_a[SIZE],expected_b[SIZE],actual[SIZE],pa[PART],pb[PART];
static void stop(int good){printf("MULTIOWNER_BENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected_a[i]=(unsigned char)((i*17+9)%251+1);expected_b[i]=(unsigned char)((i*23+89)%251+1);}}
static void pattern(int step){for(size_t i=0;i<PART;i++){pa[i]=(unsigned char)((i*29+17+step*13)%251+1);pb[i]=(unsigned char)((i*37+41+step*17)%251+1);}}
static void apply_expected(void){memcpy(expected_a,pa,PART);memcpy(expected_b,pb,PART);}
static void verify_fd(int fd,const unsigned char *expected){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush;};
static struct io_stats iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}}fclose(f);stop(0);return out;}
static int monotonic(struct io_stats a,struct io_stats b){return b.r>=a.r&&b.w>=a.w&&b.sectors>=a.sectors&&b.flush>=a.flush;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;unsigned long long start,op,end;};
struct sample{unsigned long long wall,aw,bw,at,bt;};
static void *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}
 q->start=now();q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->op=now();q->fs=q->sync=-2;
 if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}q->end=now();return NULL;}
static struct sample pair(int a,int b){pthread_t t,u;pthread_barrier_t bar;struct req x={.fd=a,.off=0,.data=pa,.bar=&bar},y={.fd=b,.off=0,.data=pb,.bar=&bar};
 if(pthread_barrier_init(&bar,NULL,3)||pthread_create(&t,NULL,writer,&x)||pthread_create(&u,NULL,writer,&y))stop(0);
 unsigned long long start=now();int r=pthread_barrier_wait(&bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD)stop(0);
 if(pthread_join(t,NULL)||pthread_join(u,NULL))stop(0);
 unsigned long long end=now();pthread_barrier_destroy(&bar);
 if(x.rc!=PART||y.rc!=PART||x.fs||x.sync||y.fs||y.sync){fprintf(stderr,"FAIL: pair %zd/%zd errno %d/%d fsync %d/%d syncfs %d/%d\n",x.rc,y.rc,x.err,y.err,x.fs,y.fs,x.sync,y.sync);stop(0);}
 if(x.start<start||y.start<start||x.end>end||y.end>end||x.op<x.start||x.end<x.op||y.op<y.start||y.end<y.op)stop(0);
 return(struct sample){end-start,x.op-x.start,y.op-y.start,x.end-x.start,y.end-y.start};}
static void timed(int a,int b,const char*phase){struct io_stats before=iostats();struct sample q=pair(a,b);struct io_stats after=iostats();ck(monotonic(before,after),"monotonic block stats");
 printf("%s_TOTAL_NS=%llu\n%s_A_PWRITE_NS=%llu\n%s_B_PWRITE_NS=%llu\n%s_A_TOTAL_NS=%llu\n%s_B_TOTAL_NS=%llu\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n",phase,q.wall,phase,q.aw,phase,q.bw,phase,q.at,phase,q.bt,phase,after.r-before.r,phase,after.w-before.w,phase,after.sectors-before.sectors,phase,after.flush-before.flush);apply_expected();verify_fd(a,expected_a);verify_fd(b,expected_b);}
static int cmp(const void*a,const void*b){unsigned long long x=*(const unsigned long long*)a,y=*(const unsigned long long*)b;return x>y?1:x<y?-1:0;}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"guest proc");baseline();
#ifdef MB_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native writer");
#else
 module("/rust_ntfs.ko");
#if defined(MB_V3)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_epoch"),"v3 singleton control");
#elif defined(MB_BIO)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_epoch,experimental_group_commit,experimental_redo_epoch_multiowner,experimental_redo_log_bio"),"A2 actual cross-owner direct log BIO");
#elif defined(MB_BUNDLE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_epoch,experimental_group_commit,experimental_redo_epoch_multiowner,experimental_redo_epoch_bundle"),"A2 actual cross-owner bundled epoch");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_epoch,experimental_group_commit,experimental_redo_epoch_multiowner"),"A2 actual cross-owner group epoch");
#endif
#endif
 int a=open(path_a,O_RDWR|O_DSYNC),b=open(path_b,O_RDWR|O_DSYNC);struct stat sa,sb;ck(a>=0&&b>=0&&!fstat(a,&sa)&&!fstat(b,&sb)&&sa.st_ino!=sb.st_ino,"distinct owner original O_DSYNC FDs");verify_fd(a,expected_a);verify_fd(b,expected_b);ck(!syncfs(a),"prior warm read and sync");
 pattern(0);timed(a,b,"FIRST");pattern(1);timed(a,b,"WARM");
 unsigned long long lat[2*REPEAT];struct io_stats before=iostats();unsigned long long start=now();
 for(int i=0;i<REPEAT;i++){pattern(i+2);struct sample q=pair(a,b);lat[2*i]=q.at;lat[2*i+1]=q.bt;}
 unsigned long long written=now();unsigned long long drain=now();int c1=close(a),c2=close(b),u=umount("/mnt");unsigned long long end=now();struct io_stats after=iostats();
 ck(!c1&&!c2&&!u&&monotonic(before,after),"all 16 pairs and durable clean final drain");apply_expected();qsort(lat,2*REPEAT,sizeof(lat[0]),cmp);size_t n=2*REPEAT;
 printf("SUSTAIN_WRITE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\nSUSTAIN_WRITE_IOS=%llu\nSUSTAIN_WRITE_SECTORS=%llu\nSUSTAIN_FLUSH_IOS=%llu\nSUSTAIN_ACK_P50_NS=%llu\nSUSTAIN_ACK_P95_NS=%llu\nSUSTAIN_ACK_MAX_NS=%llu\n",written-start,end-drain,written-start+end-drain,after.w-before.w,after.sectors-before.sectors,after.flush-before.flush,(lat[(n-1)/2]+lat[n/2])/2,lat[(95*n+99)/100-1],lat[n-1]);
 unsigned long long groups=0,members=0,pairs=0,attempted=0,committed=0,unmerged=0,solo=0,multi=0,bundles=0,large=0;int found=0,gfound=0,mfound=0,bfound=0;int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual guest counters");char line[4096];ssize_t k;
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_EPOCH groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH groups=%llu members=%llu",&groups,&members)==2,"actual epoch counters");found++;}p=strstr(line,"RNTFS_GROUP pairs=");if(p){ck(sscanf(p,"RNTFS_GROUP pairs=%llu attempted=%llu committed=%llu unmerged=%llu solo=%llu",&pairs,&attempted,&committed,&unmerged,&solo)==5,"actual writer group counters");gfound++;}p=strstr(line,"RNTFS_REDO_EPOCH_MULTIOWNER groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_MULTIOWNER groups=%llu",&multi)==1,"actual multiowner count");mfound++;}p=strstr(line,"RNTFS_REDO_EPOCH_BUNDLE bundles=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_BUNDLE bundles=%llu large=%llu",&bundles,&large)==2,"actual bundle count");bfound++;}}
 close(fd);
 unsigned long long spans=0,blocks=0,fallback=0,failed=0;int lfound=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual log BIO counters");
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_LOG_BIO spans=");if(p){ck(sscanf(p,"RNTFS_REDO_LOG_BIO spans=%llu blocks=%llu fallback=%llu failed=%llu",&spans,&blocks,&fallback,&failed)==4,"actual direct log BIO counts");lfound++;}}close(fd);
#ifdef MB_BIO
 ck(lfound==1&&spans+fallback==36&&blocks==9*spans&&!failed,"all original member payload completions accounted");
#else
 ck(!lfound&&!spans&&!blocks&&!fallback&&!failed,"no direct log BIO in control");
#endif
 printf("LOG_BIO_SPANS=%llu\nLOG_BIO_BLOCKS=%llu\nLOG_BIO_FALLBACK=%llu\nLOG_BIO_FAILED=%llu\n",spans,blocks,fallback,failed);
#if defined(MB_GROUP)||defined(MB_BUNDLE)||defined(MB_BIO)
 ck(found==1&&gfound==1&&mfound==1&&multi==groups&&groups==committed&&members==2*groups&&groups<=18&&attempted==committed&&pairs==attempted+unmerged,"actual cross-owner grouping consistent (no assumed count)");
# ifdef MB_BUNDLE
 ck(bfound==1&&bundles==groups&&large==0,"actual bounded payload bundle count");
# else
 ck(bfound==0&&bundles==0&&large==0,"unbundled group control");
# endif
#elif defined(MB_V3)
 ck(found==1&&gfound==0&&mfound==0&&bfound==0&&groups==0&&members==0,"v3 singleton zero groups");
#else
 ck(found==0&&gfound==0&&mfound==0&&bfound==0&&groups==0&&members==0,"native no epoch grouping");
#endif
 printf("EPOCH_GROUPS=%llu\nEPOCH_MEMBERS=%llu\nGROUP_PAIRS=%llu\nGROUP_ATTEMPTED=%llu\nGROUP_COMMITTED=%llu\nGROUP_UNMERGED=%llu\nGROUP_SOLO=%llu\nMULTIOWNER_GROUPS=%llu\nBUNDLE_GROUPS=%llu\nBUNDLE_LARGE=%llu\n",groups,members,pairs,attempted,committed,unmerged,solo,multi,bundles,large);
#ifdef MB_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final drain");fd=open(path_a,O_RDONLY);ck(fd>=0,"open native first owner");verify_fd(fd,expected_a);close(fd);fd=open(path_b,O_RDONLY);ck(fd>=0,"open native second owner");verify_fd(fd,expected_b);close(fd);ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}
