/* SPDX-License-Identifier: GPL-2.0-only */
/* Matched v2 witnessed shadow strict writes; test guest PID1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#if defined(QB_PARTIAL)
#define N 8
#define PART (B+17)
#define ROUNDED 3
#elif defined(QB_WIDE8)
#define N 8
#define PART (4*B)
#define ROUNDED 4
#elif defined(QB_SERIAL)
#define N 1
#define PART SIZE
#define ROUNDED 32
#elif defined(QB_SERIAL4K)||defined(QB_WALK)
#define N 1
#define PART B
#define ROUNDED 1
#else
#define N 8
#define PART B
#define ROUNDED 1
#endif
#define REPEAT 16
#define BASE "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_packed,experimental_redo_packed_shadow_format,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_packed_highwater"
#define QUEUE ",experimental_group_commit,experimental_redo_epoch_queue,experimental_redo_epoch_queue_partial"
#define FILES 1
static const char *names[2]={"/mnt/frag-write.bin","/mnt/second-write.bin"};
static unsigned char expected[2][SIZE],actual[SIZE],patterns[REPEAT+2][N][PART];
static const unsigned char (*data)[PART];
static int step_idx;
static void stop(int good){printf("EPOCH_QUEUE_BENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static int owner(int i){return FILES==2?i/4:0;}
static off_t offset(int i){
#ifdef QB_WALK
 (void)i;return step_idx*B;
#elif defined(QB_PARTIAL)
 return i*(SIZE/N)+B-7;
#else
 return i*(SIZE/N);
#endif
}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected[0][i]=(unsigned char)((17*i+9)%251+1);expected[1][i]=(unsigned char)((23*i+89)%251+1);}}
/* Unique reproducible high-entropy bytes for each caller and round,
 * precomputed before any timed interval in all variants. */
static uint64_t mix(uint64_t *s){uint64_t z=(*s+=UINT64_C(0x9e3779b97f4a7c15));z=(z^(z>>30))*UINT64_C(0xbf58476d1ce4e5b9);z=(z^(z>>27))*UINT64_C(0x94d049bb133111eb);return z^(z>>31);}
static void init_patterns(void){for(int t=0;t<REPEAT+2;t++)for(int i=0;i<N;i++){uint64_t x=UINT64_C(0xd6e8feb86659fd93)^((uint64_t)(t+1)*UINT64_C(0x9e3779b97f4a7c15))^((uint64_t)(i+1)*UINT64_C(0xa0761d6478bd642f));for(size_t j=0;j<PART;){uint64_t v=mix(&x);for(unsigned k=0;k<8&&j<PART;k++,j++)patterns[t][i][j]=(unsigned char)(v>>(8*k));}}}
static void pattern(int step){if(step<0||step>=REPEAT+2)stop(0);step_idx=step;data=patterns[step];}
static void apply_expected(void){for(int i=0;i<N;i++)memcpy(expected[owner(i)]+offset(i),data[i],PART);}
static void verify_fd(int fd,int own){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected[own],SIZE),"complete exact logical payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify_paths(void){for(int i=0;i<FILES;i++){int fd=open(names[i],O_RDONLY);ck(fd>=0,"open exact owner");verify_fd(fd,i);close(fd);}}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush;};
static struct io_stats iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}}fclose(f);stop(0);return out;}
static int monotonic(struct io_stats a,struct io_stats b){return b.r>=a.r&&b.w>=a.w&&b.sectors>=a.sectors&&b.flush>=a.flush;}
struct req{int fd;off_t off;const unsigned char*data;ssize_t rc;int err,fs,sync;pthread_barrier_t*bar;unsigned long long start,op,end;};
struct sample{unsigned long long wall,ack[N],write[N];};
static void *writer(void *arg){struct req*q=arg;int r=pthread_barrier_wait(q->bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD){q->rc=-2;return NULL;}
 q->start=now();q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->op=now();q->fs=q->sync=-2;if(q->rc==PART){
#ifdef QB_DSYNC_ONLY
 q->fs=q->sync=0; /* O_DSYNC return itself is the durable fence. */
#else
 q->fs=fsync(q->fd);q->sync=syncfs(q->fd);
#endif
 }q->end=now();return NULL;}
static struct sample launch(int *fds,int step){pthread_t ts[N];pthread_barrier_t bar;struct req q[N];struct sample out={0};pattern(step);
 if(pthread_barrier_init(&bar,NULL,N+1))stop(0);
 for(int i=0;i<N;i++)q[i]=(struct req){.fd=fds[i],.off=offset(i),.data=data[i],.bar=&bar};
 for(int k=0;k<N;k++){int i=step&1?N-1-k:k;if(pthread_create(&ts[i],NULL,writer,&q[i]))stop(0);}
 unsigned long long start=now();int r=pthread_barrier_wait(&bar);if(r!=0&&r!=PTHREAD_BARRIER_SERIAL_THREAD)stop(0);for(int i=0;i<N;i++)if(pthread_join(ts[i],NULL))stop(0);unsigned long long end=now();pthread_barrier_destroy(&bar);
 for(int i=0;i<N;i++){if(q[i].rc!=PART||q[i].fs||q[i].sync){fprintf(stderr,"FAIL: caller %d rc%zd errno%d fsync%d syncfs%d\n",i,q[i].rc,q[i].err,q[i].fs,q[i].sync);stop(0);}if(q[i].start<start||q[i].end>end||q[i].op<q[i].start||q[i].end<q[i].op)stop(0);out.ack[i]=q[i].end-q[i].start;out.write[i]=q[i].op-q[i].start;}
 out.wall=end-start;return out;}
static int cmp(const void*a,const void*b){unsigned long long x=*(const unsigned long long*)a,y=*(const unsigned long long*)b;return x>y?1:x<y?-1:0;}
static void lat(const char*phase,const char*kind,unsigned long long *v,size_t n){qsort(v,n,sizeof(v[0]),cmp);printf("%s_%s_P50_NS=%llu\n%s_%s_P95_NS=%llu\n%s_%s_MAX_NS=%llu\n",phase,kind,(v[(n-1)/2]+v[n/2])/2,phase,kind,v[(95*n+99)/100-1],phase,kind,v[n-1]);}
static void timed(int*fds,int step,const char*phase){struct io_stats before=iostats();struct sample q=launch(fds,step);struct io_stats after=iostats();ck(monotonic(before,after),"monotonic block stats");printf("%s_TOTAL_NS=%llu\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n",phase,q.wall,phase,after.r-before.r,phase,after.w-before.w,phase,after.sectors-before.sectors,phase,after.flush-before.flush);lat(phase,"ACK",q.ack,N);lat(phase,"PWRITE",q.write,N);apply_expected();verify_paths();}
static void stats(void){
 unsigned long long groups=0,members=0,h[8]={0},fallback=0,terminal=0,waits=0,pe=0,pm=0,pp=0,ep=0,hdr=0,pl=0,ret=0,partial=0,rmw=0,direct=0,gather=0,hint=0;unsigned max_ready=0,max_active=0,highwater=0,dirtrigger=0,pooltrigger=0;unsigned long long fusions=0,bcalls=0,bblocks=0,bwraps=0,bfailed=0,sret=0,sblocks=0,sfuse=0,scap=0,saret=0,sfall=0,sack=0;
 unsigned crc_flags=0,crc_opt=0;int crc_found=0;int bfound=0,sfound=0,safound=0;int pfound=0,qfound=0,gfound=0,afound=0,rfound=0,hfound=0,ffound=0;int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual guest counters");char line[4096];ssize_t k;
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_EPOCH groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH groups=%llu members=%llu",&groups,&members)==2,"actual durable groups");gfound++;}
 p=strstr(line,"RNTFS_REDO_EPOCH_QUEUE h1=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_QUEUE h1=%llu h2=%llu h3=%llu h4=%llu h5=%llu h6=%llu h7=%llu h8=%llu fallback=%llu terminal=%llu max_ready=%u max_active=%u ticket_waits=%llu",&h[0],&h[1],&h[2],&h[3],&h[4],&h[5],&h[6],&h[7],&fallback,&terminal,&max_ready,&max_active,&waits)==13,"actual queue histogram");qfound++;}
 p=strstr(line,"RNTFS_REDO_PACKED peak_epochs=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED peak_epochs=%llu peak_members=%llu peak_payload=%llu epochs=%llu headers=%llu payload=%llu retires=%llu",&pe,&pm,&pp,&ep,&hdr,&pl,&ret)==7,"actual packed log stats");pfound++;}
 p=strstr(line,"RNTFS_REDO_EPOCH_PARTIAL members=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_PARTIAL members=%llu rmw_blocks=%llu",&partial,&rmw)==2,"actual grouped boundary RMW");rfound++;}
 p=strstr(line,"RNTFS_REDO_EPOCH_ADAPTIVE direct=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_ADAPTIVE direct=%llu gathered=%llu hint=%llu",&direct,&gather,&hint)==3,"actual adaptive decisions");afound++;}
 p=strstr(line,"RNTFS_REDO_PACKED_POLICY highwater=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_POLICY highwater=%u dir_trigger=%u payload_trigger=%u",&highwater,&dirtrigger,&pooltrigger)==3,"actual occupancy policy");hfound++;}
 p=strstr(line,"RNTFS_REDO_PACKED_FUSION fusions=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_FUSION fusions=%llu",&fusions)==1,"actual shared-barrier retirements");ffound++;}
 p=strstr(line,"RNTFS_PACKED_NATIVE_CRC32C flags=");if(p){ck(sscanf(p,"RNTFS_PACKED_NATIVE_CRC32C flags=%u optimized=%u",&crc_flags,&crc_opt)==2,"actual kernel CRC32C runtime flags");crc_found++;}
 p=strstr(line,"RNTFS_REDO_PACKED_SHADOW_ASYNC captures=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_SHADOW_ASYNC captures=%llu retires=%llu fallbacks=%llu proof_acks=%llu",&scap,&saret,&sfall,&sack)==4,"actual off-lock proof stats");safound++;}
 p=strstr(line,"RNTFS_REDO_PACKED_SHADOW retires=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_SHADOW retires=%llu blocks=%llu fusions=%llu",&sret,&sblocks,&sfuse)==3,"actual shadow retirement stats");sfound++;}
 p=strstr(line,"RNTFS_REDO_PACKED_POOL_BATCH calls=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_POOL_BATCH calls=%llu blocks=%llu wraps=%llu failed=%llu",&bcalls,&bblocks,&bwraps,&bfailed)==4,"actual full-pool completion stats");bfound++;}}
 close(fd);unsigned long long seen=0,ng=0,nm=0,nh=0;for(int i=0;i<8;i++){seen+=(i+1)*h[i];nh+=h[i];if(i){ng+=h[i];nm+=(i+1)*h[i];}}
#ifdef QB_NATIVE
 ck(!pfound&&!qfound&&!gfound&&!afound&&!rfound&&!hfound&&!ffound&&!sfound&&!sret&&!sblocks&&!sfuse&&!ep&&!seen&&!ng&&!nm&&!nh,"native no private stats");
#else
 ck(pfound==1&&gfound==1&&ep>0&&pe>0&&pe<=14&&pm<=112&&pp<=258&&hdr==ep&&pl==hdr+(unsigned long long)N*(REPEAT+2)*ROUNDED&&ret>0&&ret<=ep,"exact packed log/capacity accounting");
 ck(hfound==1&&highwater==1&&dirtrigger==12&&pooltrigger==193,"same explicit highwater policy");
 ck(sfound==1&&sret<=ret&&sfuse<=sret&&sblocks<=(unsigned long long)N*(REPEAT+2)*ROUNDED,"exact bounded shadow counters");
#if !defined(QB_SHADOW)&&!defined(QB_SHADOWFUSE)&&!defined(QB_SHADOWASYNC)
 ck(!sret&&!sblocks&&!sfuse,"v2 control with shadow policy disabled");
#elif defined(QB_SHADOW)||defined(QB_SHADOWASYNC)
 ck(!sfuse,"standalone shadow policy never fuses");
#endif
#ifdef QB_SHADOWASYNC
 ck(safound==1&&scap==saret+sfall&&saret<=sret&&sack<=ep,"actual off-lock captures retire/fallback and proof ACK counts");
#else
 ck(!safound&&!scap&&!saret&&!sfall&&!sack,"non-async policy no off-lock stats");
#endif
#ifdef QB_WALK
 ck(!sret&&!sblocks&&!sfuse,"disjoint workload no shadow retirement");
#endif

#ifdef QB_FUSEDADAPTIVE
 ck(ffound==1&&fusions<=ret,"actual fused policy retire accounting");
#else
 ck(!ffound&&!fusions,"no fused policy in control");
#endif
#ifdef QB_SINGLE
 ck(!qfound&&!rfound&&!afound&&!groups&&!members&&!seen&&!ng&&!nm&&!nh&&ep==(unsigned long long)N*(REPEAT+2),"strict packed singleton control");
#else
 ck(qfound==1&&rfound==1&&seen==(unsigned long long)N*(REPEAT+2)&&ep==nh&&groups==ng&&members==nm&&!fallback&&!terminal&&max_ready<=16&&max_active<=16,"strict queue histogram exact and bounded");
#ifdef QB_PARTIAL
 ck(partial==members&&rmw==2*members,"each partial group checked both edge blocks");
#else
 ck(!partial&&!rmw,"aligned control no edge reads");
#endif
#if defined(QB_ADAPTIVE)||defined(QB_FUSEDADAPTIVE)||defined(QB_POOLBATCH)||defined(QB_SHADOW)||defined(QB_SHADOWFUSE)||defined(QB_SHADOWASYNC)
 ck(afound==1&&direct+gather==nh&&hint<=gather,"adaptive decisions exact");
#if defined(QB_SERIAL)||defined(QB_SERIAL4K)||defined(QB_WALK)
 ck(direct==REPEAT+2&&!gather&&!hint&&!groups,"fresh solitary stream no gather delay");
#endif
#else
 ck(!afound&&!direct&&!gather&&!hint,"static queue no adaptive decisions");
#endif
#endif
#endif
#ifdef QB_POOLBATCH
 ck(bfound==1&&!bfailed&&bwraps<=bcalls,"explicit pool-only stats, no attempted errors");
 #ifdef QB_SERIAL
 ck(bcalls==REPEAT+2&&bblocks==33*(REPEAT+2)&&bwraps==2,"exact serial33 completion and wrap");
 #elif defined(QB_WIDE8)
 ck(bcalls==h[7]&&bblocks==33*h[7],"exact full8×16KiB payload33 completion count");
 #else
 ck(!bcalls&&!bblocks&&!bwraps,"smaller epochs retain original completion path");
 #endif
#else
 ck(!bfound&&!bcalls&&!bblocks&&!bwraps&&!bfailed,"no pool batch in control");
#endif
#ifdef QB_CRC_EXPECTED
 ck(crc_found==1&&crc_opt==!!(crc_flags&4),"actual native CRC32C preflight and runtime dispatch");
#else
 ck(!crc_found&&!crc_flags&&!crc_opt,"software CRC/native filesystem reference has no packed CRC report");
#endif
 printf("CRC_NATIVE=%d\nCRC_OPTIMIZED=%u\nCRC_FLAGS=%u\n",crc_found,crc_opt,crc_flags);
 printf("SHADOW_RETIRES=%llu\nSHADOW_BLOCKS=%llu\nSHADOW_FUSIONS=%llu\n",sret,sblocks,sfuse);
 printf("SHADOW_ASYNC_CAPTURES=%llu\nSHADOW_ASYNC_RETIRES=%llu\nSHADOW_ASYNC_FALLBACKS=%llu\nSHADOW_ASYNC_PROOF_ACKS=%llu\n",scap,saret,sfall,sack);
 printf("PACK_POOL_CALLS=%llu\nPACK_POOL_BLOCKS=%llu\nPACK_POOL_WRAPS=%llu\nPACK_POOL_FAILED=%llu\n",bcalls,bblocks,bwraps,bfailed);
 printf("EPOCH_GROUPS=%llu\nEPOCH_MEMBERS=%llu\n",groups,members);for(int i=0;i<8;i++)printf("QH%d=%llu\n",i+1,h[i]);
 printf("QUEUE_FALLBACK=%llu\nQUEUE_TERMINAL=%llu\nMAX_READY=%u\nMAX_ACTIVE=%u\nTICKET_WAITS=%llu\n",fallback,terminal,max_ready,max_active,waits);
 printf("PACK_PEAK_EPOCHS=%llu\nPACK_PEAK_MEMBERS=%llu\nPACK_PEAK_PAYLOAD=%llu\nPACK_EPOCHS=%llu\nPACK_HEADERS=%llu\nPACK_PAYLOAD=%llu\nPACK_RETIRES=%llu\n",pe,pm,pp,ep,hdr,pl,ret);
 printf("PARTIAL_MEMBERS=%llu\nRMW_BLOCKS=%llu\nADAPT_DIRECT=%llu\nADAPT_GATHER=%llu\nADAPT_HINT=%llu\n",partial,rmw,direct,gather,hint);
 printf("PACK_HIGHWATER=%u\nPACK_DIR_TRIGGER=%u\nPACK_PAYLOAD_TRIGGER=%u\nPACK_FUSIONS=%llu\n",highwater,dirtrigger,pooltrigger,fusions);
#ifdef QB_DSYNC_ONLY
 printf("DSYNC_ONLY=1\n");
#else
 printf("DSYNC_ONLY=0\n");
#endif
}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"guest proc");baseline();
#ifdef QB_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native writer");
#else
 module("/rust_ntfs.ko");
#ifdef QB_SINGLE
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE),"packed strict singleton control");
#elif defined(QB_FUSEDADAPTIVE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive,experimental_redo_packed_fuse"),"packed highwater adaptive fused rounded-disjoint queue");
#elif defined(QB_POOLBATCH)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive,experimental_redo_packed_payload_batch"),"packed adaptive highwater full-pool completion queue");
#elif defined(QB_SHADOWFUSE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive,experimental_redo_packed_shadow_retire,experimental_redo_packed_shadow_fuse"),"v2 adaptive highwater witnessed shadow fusion");
#elif defined(QB_SHADOWASYNC)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive,experimental_redo_packed_shadow_retire,experimental_redo_packed_shadow_async"),"v2 adaptive highwater off-lock shadow proof");
#elif defined(QB_SHADOW)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive,experimental_redo_packed_shadow_retire"),"v2 adaptive highwater standalone shadow");
#elif defined(QB_ADAPTIVE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE ",experimental_redo_epoch_queue_adaptive"),"packed adaptive rounded-disjoint queue");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE QUEUE),"packed static rounded-disjoint queue");
#endif
#endif
 init_patterns();
 int fds[N];for(int i=0;i<N;i++){fds[i]=open(names[owner(i)],O_RDWR|O_DSYNC);ck(fds[i]>=0,"original O_DSYNC FD");}verify_paths();ck(!syncfs(fds[0]),"prior warm read and sync");timed(fds,0,"FIRST");timed(fds,1,"WARM");
 unsigned long long ack[N*REPEAT],writes[N*REPEAT];struct io_stats before=iostats();unsigned long long start=now();
 for(int i=0;i<REPEAT;i++){struct sample q=launch(fds,i+2);memcpy(ack+i*N,q.ack,sizeof(q.ack));memcpy(writes+i*N,q.write,sizeof(q.write));}
 unsigned long long written=now();unsigned long long drain=now();int closing=0;for(int i=0;i<N;i++)closing|=close(fds[i]);int u=umount("/mnt");unsigned long long end=now();struct io_stats after=iostats();ck(!closing&&!u&&monotonic(before,after),"all repeated writes plus durable clean final drain");
#ifdef QB_WALK
 for(int step=2;step<REPEAT+2;step++){pattern(step);apply_expected();}
#else
 apply_expected();
#endif
 printf("SUSTAIN_WRITE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\nSUSTAIN_WRITE_IOS=%llu\nSUSTAIN_WRITE_SECTORS=%llu\nSUSTAIN_FLUSH_IOS=%llu\n",written-start,end-drain,written-start+end-drain,after.w-before.w,after.sectors-before.sectors,after.flush-before.flush);lat("SUSTAIN","ACK",ack,N*REPEAT);lat("SUSTAIN","PWRITE",writes,N*REPEAT);stats();
#ifdef QB_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}
