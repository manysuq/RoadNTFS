/* SPDX-License-Identifier: GPL-2.0-only */
/* Private QEMU PID1 benchmark: ordinary O_RDWR return, explicit separate
 * final fsync and clean unmount. No timed per-syscall persistence fence. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdint.h>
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
/* 128 distinct 128KiB overwrites (16MiB) in either one or four lanes,
 * first/warm rewrite only each lane's first request before long stream. */
#define PART (32*B)
#define SIZE (128*PART)
#define ROUND_BLOCKS 32
#ifdef SB_MULTI
#define N 4
#else
#define N 1
#endif
#define REPEAT (128/N)
#define STEPS (REPEAT+2)
#define FILES 1
#if defined(BB_WIDE)
#define WB_CAP 128
#define WB_OPTIONS ",experimental_redo_buffered_wide,experimental_redo_buffered_full_page"
#elif defined(BB_MAX)
#define WB_CAP 256
#define WB_OPTIONS ",experimental_redo_buffered_max,experimental_redo_buffered_full_page"
#elif defined(BB_FAST)
#define WB_CAP 32
#define WB_OPTIONS ",experimental_redo_buffered_full_page"
#else
#define WB_CAP 32
#define WB_OPTIONS ""
#endif
#define BASE "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_packed,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_packed_highwater"
#define QUEUE ",experimental_group_commit,experimental_redo_epoch_queue,experimental_redo_epoch_queue_partial,experimental_redo_epoch_queue_adaptive"
static const char*names[]={"/mnt/stream.bin"};
static unsigned char expected[FILES][SIZE], actual[SIZE], patterns[STEPS][N][PART];
static void stop(int good){printf("PACKED_BUFFERED_STREAM_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static int owner(int i){(void)i;return 0;}
static off_t offset(int i,int step){return (off_t)i*(SIZE/N)+(step<2?0:(off_t)(step-2)*PART);}
static uint64_t mix(uint64_t *s){uint64_t z=(*s+=UINT64_C(0x9e3779b97f4a7c15));z=(z^(z>>30))*UINT64_C(0xbf58476d1ce4e5b9);z=(z^(z>>27))*UINT64_C(0x94d049bb133111eb);return z^(z>>31);}
static void init_patterns(void){for(int i=0;i<FILES;i++)for(size_t j=0;j<SIZE;j++)expected[i][j]=(unsigned char)((i?23*j+89:17*j+9)%251+1);for(int t=0;t<STEPS;t++)for(int i=0;i<N;i++){uint64_t x=UINT64_C(0xd6e8feb86659fd93)^((uint64_t)(t+1)*UINT64_C(0x9e3779b97f4a7c15))^((uint64_t)(i+1)*UINT64_C(0xa0761d6478bd642f));for(size_t j=0;j<PART;){uint64_t v=mix(&x);for(unsigned k=0;k<8&&j<PART;k++,j++)patterns[t][i][j]=(unsigned char)(v>>(8*k));}}}
static void apply_expected(int begin,int steps){for(int t=begin;t<begin+steps;t++)for(int i=0;i<N;i++)memcpy(expected[owner(i)]+offset(i,t),patterns[t][i],PART);}
static void verify_fd(int fd,int own){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected[own],SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify_paths(void){for(int i=0;i<FILES;i++){int fd=open(names[i],O_RDONLY);ck(fd>=0,"open exact owner");verify_fd(fd,i);ck(!close(fd),"readback close");}}
/* First/warm readback only touches the just-written lane heads. Do not
 * prefill the other 16MiB of pages so distinct stream writes encounter
 * ordinary cold pagecache population. Seed already exact in host oracle. */
static void verify_touched(int t){int fd=open(names[0],O_RDONLY);ck(fd>=0,"open first/warm readback");for(int i=0;i<N;i++){off_t pos=offset(i,t);ck(pread(fd,actual,PART,pos)==PART&&!memcmp(actual,expected[0]+pos,PART),"exact first/warm lane head");}ck(!close(fd),"readback close");}
static uint64_t now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush;};
static struct io_stats iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}}fclose(f);stop(0);return out;}
static void io(const char*p,struct io_stats a,struct io_stats b){ck(b.r>=a.r&&b.w>=a.w&&b.sectors>=a.sectors&&b.flush>=a.flush,"monotonic guest block stats");printf("%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n",p,b.r-a.r,p,b.w-a.w,p,b.sectors-a.sectors,p,b.flush-a.flush);}
struct req{int fd,index,first,steps,err;ssize_t bad;uint64_t *lat;pthread_barrier_t *bar;};
static void *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->bad=-2;return NULL;}for(int k=0;k<q->steps;k++){int t=q->first+k;uint64_t a=now();ssize_t z=pwrite(q->fd,patterns[t][q->index],PART,offset(q->index,t));int e=errno;uint64_t b=now();if(z!=PART||b<a){q->bad=z?z:-2;q->err=e;return NULL;}q->lat[k]=b-a;}return NULL;}
static int cmp(const void*a,const void*b){uint64_t x=*(const uint64_t*)a,y=*(const uint64_t*)b;return x>y?1:x<y?-1:0;}
static void lat(const char*p,uint64_t*v,size_t n){qsort(v,n,sizeof(*v),cmp);printf("%s_PWRITE_P50_NS=%llu\n%s_PWRITE_P95_NS=%llu\n%s_PWRITE_MAX_NS=%llu\n",p,(unsigned long long)((v[(n-1)/2]+v[n/2])/2),p,(unsigned long long)v[(95*n+99)/100-1],p,(unsigned long long)v[n-1]);}
static uint64_t launch(int*fds,int first,int steps,uint64_t*latency){pthread_t ts[N];struct req q[N];pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,N+1),"init persistent phase barrier");for(int i=0;i<N;i++)q[i]=(struct req){.fd=fds[i],.index=i,.first=first,.steps=steps,.lat=latency+i*steps,.bar=&bar};for(int k=0;k<N;k++){int i=first&1?N-1-k:k;if(pthread_create(&ts[i],NULL,writer,&q[i]))stop(0);}uint64_t start=now();int r=pthread_barrier_wait(&bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD)stop(0);for(int i=0;i<N;i++)if(pthread_join(ts[i],NULL))stop(0);uint64_t end=now();pthread_barrier_destroy(&bar);for(int i=0;i<N;i++)if(q[i].bad){fprintf(stderr,"FAIL: caller%d rc%zd errno%d\n",i,q[i].bad,q[i].err);stop(0);}return end-start;}
static void phase(int*fds,int t,const char*p){uint64_t v[N];struct io_stats a=iostats();uint64_t wall=launch(fds,t,1,v);struct io_stats b=iostats();printf("%s_WRITE_NS=%llu\n",p,(unsigned long long)wall);io(p,a,b);lat(p,v,N);apply_expected(t,1);verify_touched(t);}
static void stats(void){unsigned long long ep=0,hdr=0,pl=0,ret=0,pe=0,pm=0,pp=0,groups=0,members=0;unsigned long long calls=0,bytes=0,we=0,wm=0,wp=0,err=0,mp=0,mm=0,cap=0,full=0,shortfix=0,fill=0;int found=0,gfound=0,wfound=0;int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual private log stats");char line[4096];ssize_t k;while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_PACKED peak_epochs=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED peak_epochs=%llu peak_members=%llu peak_payload=%llu epochs=%llu headers=%llu payload=%llu retires=%llu",&pe,&pm,&pp,&ep,&hdr,&pl,&ret)==7,"packed accounting");found++;}p=strstr(line,"RNTFS_REDO_EPOCH groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH groups=%llu members=%llu",&groups,&members)==2,"actual epoch group accounting");gfound++;}p=strstr(line,"RNTFS_BUFFERED calls=");if(p){ck(sscanf(p,"RNTFS_BUFFERED calls=%llu bytes=%llu wb_epochs=%llu wb_members=%llu wb_pages=%llu errors=%llu max_pages=%llu max_members=%llu capacity=%llu full_new=%llu short_fix=%llu fill_reads=%llu",&calls,&bytes,&we,&wm,&wp,&err,&mp,&mm,&cap,&full,&shortfix,&fill)==12,"actual buffered writeback accounting");wfound++;}}close(fd);
#ifdef BB_NATIVE
 ck(!found&&!gfound&&!ep&&!groups&&!members&&!wfound,"native no private log stats");
#else
 ck(found==1&&gfound==1&&ep>0&&pe>0&&pe<=14&&pm<=112&&pp<=258&&hdr>=ep&&ret>0&&ret<=ep,"bounded packed log accounting");
#ifdef BB_STRICT
 ck(ep==(unsigned long long)STEPS*N&&!groups&&!members&&pl==hdr+(unsigned long long)STEPS*N*ROUND_BLOCKS&&!wfound,"ordinary strict writes still each commit durably");
#else
 ck(wfound==1&&calls==(unsigned long long)STEPS*N&&bytes==calls*PART&&we==ep&&wm>=ep&&wp>=wm&&pl==hdr+wp&&!err&&mp>0&&mp<=WB_CAP&&mm>0&&mm<=8&&cap==WB_CAP&&!groups&&!members,"buffered accepts exact requests and independent bounded WB units");
#endif
#endif
 printf("PACK_EPOCHS=%llu\nPACK_HEADERS=%llu\nPACK_PAYLOAD=%llu\nPACK_RETIRES=%llu\nPACK_PEAK_EPOCHS=%llu\nPACK_PEAK_MEMBERS=%llu\nPACK_PEAK_PAYLOAD=%llu\nEPOCH_GROUPS=%llu\nEPOCH_MEMBERS=%llu\n",ep,hdr,pl,ret,pe,pm,pp,groups,members);printf("WB_CALLS=%llu\nWB_BYTES=%llu\nWB_EPOCHS=%llu\nWB_MEMBERS=%llu\nWB_PAGES=%llu\nWB_ERRORS=%llu\nWB_MAX_PAGES=%llu\nWB_MAX_MEMBERS=%llu\n",calls,bytes,we,wm,wp,err,mp,mm);printf("WB_CAPACITY=%llu\nWB_FULL_NEW=%llu\nWB_SHORT_FIX=%llu\nWB_FILL_READS=%llu\n",cap,full,shortfix,fill);}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"guest proc");init_patterns();
#ifdef BB_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native ordinary buffered writer");
#elif defined(BB_BUFFERED)||defined(BB_FAST)||defined(BB_WIDE)||defined(BB_MAX)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_buffered" WB_OPTIONS),"packed explicit buffered writer");
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE),"existing strict control with ordinary flags");
#endif
 int fds[N];for(int i=0;i<N;i++){fds[i]=open(names[owner(i)],O_RDWR);ck(fds[i]>=0,"ordinary O_RDWR FD");int flags=fcntl(fds[i],F_GETFL);ck(flags>=0&&(flags&O_ACCMODE)==O_RDWR&&!(flags&(O_DSYNC|O_SYNC|O_DIRECT|O_APPEND)),"actual ordinary flags: no sync/direct/append");}struct stat st;ck(!fstat(fds[0],&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact allocated stream size, no pre-read");ck(!syncfs(fds[0]),"prior mount sync, no data warmup");phase(fds,0,"FIRST");phase(fds,1,"WARM");
 uint64_t v[N*REPEAT];struct io_stats a=iostats();uint64_t write=launch(fds,2,REPEAT,v);struct io_stats b=iostats();uint64_t t=now();int fs=fsync(fds[0]);if(FILES==2)fs|=fsync(fds[N/2]);uint64_t fence=now()-t;struct io_stats c=iostats();ck(!fs,"explicit final fsync each owner");apply_expected(2,REPEAT);t=now();int closing=0;for(int i=0;i<N;i++)closing|=close(fds[i]);int u=umount("/mnt");uint64_t drain=now()-t;struct io_stats d=iostats();ck(!closing&&!u,"successful final close and native-clean drain");
 printf("ORDINARY_FLAGS=1\nCALLS=%d\nACCEPTED_BYTES=%llu\nSUSTAIN_WRITE_NS=%llu\nFENCE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\n",N*REPEAT,(unsigned long long)N*REPEAT*PART,(unsigned long long)write,(unsigned long long)fence,(unsigned long long)drain,(unsigned long long)(write+fence+drain));io("SUSTAIN_WRITE",a,b);io("FENCE",b,c);io("DRAIN",c,d);io("SUSTAIN",a,d);lat("SUSTAIN",v,N*REPEAT);stats();
#ifdef BB_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);}
