/* SPDX-License-Identifier: GPL-2.0-only */
/* Matched actual concurrent strict writes; test guest PID1 only. */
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
#ifdef QB_WIDE4
#define N 4
#define PART (8*B)
#elif defined(QB_WIDE8)
#define N 8
#define PART (4*B)
#elif defined(QB_SERIAL)
#define N 1
#define PART SIZE
#else
#define N 8
#define PART B
#endif
#define REPEAT 16
#define BASE "experimental_redo_async_init,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"
#ifdef QB_MULTI
#define MULTI ",experimental_redo_epoch_multiowner"
#define FILES 2
#else
#define MULTI ""
#define FILES 1
#endif
static const char *names[2]={"/mnt/frag-write.bin","/mnt/second-write.bin"};
static unsigned char expected[2][SIZE],actual[SIZE],data[N][PART];
static void stop(int good){printf("EPOCH_QUEUE_BENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static int owner(int i){return FILES==2?i/4:0;}
static off_t offset(int i){return FILES==2?(i%4)*(SIZE/4):i*(SIZE/N);}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected[0][i]=(unsigned char)((17*i+9)%251+1);expected[1][i]=(unsigned char)((23*i+89)%251+1);}}
static void pattern(int step){for(int i=0;i<N;i++)for(size_t j=0;j<PART;j++)data[i][j]=(unsigned char)((17*j+19*i+13*step+37)%251+1);}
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
 q->start=now();q->rc=pwrite(q->fd,q->data,PART,q->off);q->err=errno;q->op=now();q->fs=q->sync=-2;if(q->rc==PART){q->fs=fsync(q->fd);q->sync=syncfs(q->fd);}q->end=now();return NULL;}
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
static void stats(void){unsigned long long groups=0,members=0,multi=0,bundles=0,large=0,pairs=0,attempted=0,committed=0,unmerged=0,solo=0,h[8]={0},fallback=0,terminal=0,waits=0;unsigned max_ready=0,max_active=0;
 int found=0,gfound=0,bfound=0,mfound=0,qfound=0;int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual guest counters");char line[4096];ssize_t k;
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_EPOCH groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH groups=%llu members=%llu",&groups,&members)==2,"actual epoch counters");found++;}p=strstr(line,"RNTFS_GROUP pairs=");if(p){ck(sscanf(p,"RNTFS_GROUP pairs=%llu attempted=%llu committed=%llu unmerged=%llu solo=%llu",&pairs,&attempted,&committed,&unmerged,&solo)==5,"actual pair counters");gfound++;}p=strstr(line,"RNTFS_REDO_EPOCH_MULTIOWNER groups=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_MULTIOWNER groups=%llu",&multi)==1,"actual multiowner groups");mfound++;}p=strstr(line,"RNTFS_REDO_EPOCH_BUNDLE bundles=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_BUNDLE bundles=%llu large=%llu",&bundles,&large)==2,"actual bundle counters");bfound++;}p=strstr(line,"RNTFS_REDO_EPOCH_QUEUE h1=");if(p){ck(sscanf(p,"RNTFS_REDO_EPOCH_QUEUE h1=%llu h2=%llu h3=%llu h4=%llu h5=%llu h6=%llu h7=%llu h8=%llu fallback=%llu terminal=%llu max_ready=%u max_active=%u ticket_waits=%llu",&h[0],&h[1],&h[2],&h[3],&h[4],&h[5],&h[6],&h[7],&fallback,&terminal,&max_ready,&max_active,&waits)==13,"actual queue histogram");qfound++;}}
 close(fd);
 unsigned long long bs=0,bb=0,bf=0,be=0,ve=0,vs=0,vb=0,vf=0,verr=0;int lf=0,vfound=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual direct BIO counters");
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_LOG_BIO spans=");if(p){ck(sscanf(p,"RNTFS_REDO_LOG_BIO spans=%llu blocks=%llu fallback=%llu failed=%llu",&bs,&bb,&bf,&be)==4,"actual direct BIO record counters");lf++;}p=strstr(line,"RNTFS_REDO_MULTI_BIO epochs=");if(p){ck(sscanf(p,"RNTFS_REDO_MULTI_BIO epochs=%llu spans=%llu blocks=%llu fallback=%llu failed=%llu",&ve,&vs,&vb,&vf,&verr)==5,"actual multi-span direct completion counters");vfound++;}}close(fd);
#if defined(QB_QUEUEBIO)||defined(QB_QUEUEMULTI)
 ck(lf==1&&bs+bf+vs==N*(REPEAT+2)&&bb==bs*(1+PART/B)&&!be&&!verr,"all actual member log payloads accounted");
# if defined(QB_QUEUEMULTI)
 ck(vfound==1&&ve+vf==groups&&vb==vs*(1+PART/B),"all vector epoch completions or explicit pre-IO fallback");
# else
 ck(!vfound&&!ve&&!vs&&!vb&&!vf,"sequential direct BIO control");
# endif
 ck(found==1&&gfound==1&&!bfound&&qfound==1&&mfound==(FILES==2)&&terminal==0&&max_ready<=16&&max_active<=16,"queue counters exact bounded (no old bundle)");
#else
 ck(!lf&&!vfound&&!bs&&!bb&&!bf&&!be&&!ve&&!vs&&!vb&&!vf&&!verr,"no direct BIO in control");
#endif
 printf("BIO_SPANS=%llu\nBIO_BLOCKS=%llu\nBIO_FALLBACK=%llu\nBIO_FAILED=%llu\nVECTOR_EPOCHS=%llu\nVECTOR_SPANS=%llu\nVECTOR_BLOCKS=%llu\nVECTOR_FALLBACK=%llu\nVECTOR_FAILED=%llu\n",bs,bb,bf,be,ve,vs,vb,vf,verr);
 unsigned long long pe=0,pm=0,pp=0,ep=0,hdr=0,pl=0,ret=0;int pfound=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual packed stats");
 while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_PACKED peak_epochs=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED peak_epochs=%llu peak_members=%llu peak_payload=%llu epochs=%llu headers=%llu payload=%llu retires=%llu",&pe,&pm,&pp,&ep,&hdr,&pl,&ret)==7,"actual packed occupancy/log traffic");pfound++;}}close(fd);
#if defined(QB_PACKED)||defined(QB_HIGHWATER)||defined(QB_FUSE)||defined(QB_HIGHFUSE)||defined(QB_PREPARED)||defined(QB_HIGHPREP)
 ck(pfound==1&&pe<=14&&pm<=112&&pp<=258&&ep>0&&hdr==ep&&pl==hdr+N*(REPEAT+2)*(PART/B)&&ret<=ep,"exact packed log stats and capacity");
 ck(found==1&&gfound==1&&!bfound&&qfound==1&&mfound==(FILES==2)&&terminal==0&&max_ready<=16&&max_active<=16,"packed queue counters bounded");
#else
 ck(!pfound&&!pe&&!pm&&!pp&&!ep&&!hdr&&!pl&&!ret,"no packed log in comparison control");
#endif
 unsigned hi=0,dt=0,pt=0;int policy=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual policy");while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_PACKED_POLICY highwater=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_POLICY highwater=%u dir_trigger=%u payload_trigger=%u",&hi,&dt,&pt)==3,"actual occupancy trigger");policy++;}}close(fd);
#if defined(QB_HIGHWATER)||defined(QB_HIGHFUSE)||defined(QB_HIGHPREP)
 ck(policy==1&&hi==1&&dt==12&&pt==193,"actual highwater checkpoint trigger");
#elif defined(QB_PACKED)||defined(QB_FUSE)||defined(QB_PREPARED)
 ck(policy==1&&hi==0&&dt==7&&pt==129,"actual half occupancy checkpoint trigger");
#else
 ck(!policy&&!hi&&!dt&&!pt,"no packed occupancy policy in control");
#endif
 printf("PACK_HIGHWATER=%u\nPACK_DIR_TRIGGER=%u\nPACK_PAYLOAD_TRIGGER=%u\n",hi,dt,pt);
 unsigned long long fusions=0;int ff=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual fusion count");while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_PACKED_FUSION fusions=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_FUSION fusions=%llu",&fusions)==1,"actual shared-barrier retirements");ff++;}}close(fd);
#if defined(QB_FUSE)||defined(QB_HIGHFUSE)||defined(QB_PREPARED)||defined(QB_HIGHPREP)
 ck(ff==1&&fusions<=ret,"explicit fused policy actual retire count");
#else
 ck(!ff&&!fusions,"no fused policy in control");
#endif
 printf("PACK_FUSIONS=%llu\n",fusions);
 unsigned long long offers=0,claims=0,pf=0,declined=0;int ppf=0;fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual prepared count");while((k=read(fd,line,sizeof(line)-1))>0){line[k]=0;char*p=strstr(line,"RNTFS_REDO_PACKED_PREPARED offers=");if(p){ck(sscanf(p,"RNTFS_REDO_PACKED_PREPARED offers=%llu claims=%llu fused=%llu declined=%llu",&offers,&claims,&pf,&declined)==4,"actual prepared handoff stats");ppf++;}}close(fd);
#if defined(QB_PREPARED)||defined(QB_HIGHPREP)
 ck(ppf==1&&offers==claims+declined&&pf<=claims&&pf==fusions,"each actual offer claimed/declined, only prepared fusions");
#else
 ck(!ppf&&!offers&&!claims&&!pf&&!declined,"no prepared policy in control");
#endif
 printf("PACK_PREP_OFFERS=%llu\nPACK_PREP_CLAIMS=%llu\nPACK_PREP_FUSED=%llu\nPACK_PREP_DECLINED=%llu\n",offers,claims,pf,declined);


 printf("PACK_PEAK_EPOCHS=%llu\nPACK_PEAK_MEMBERS=%llu\nPACK_PEAK_PAYLOAD=%llu\nPACK_EPOCHS=%llu\nPACK_HEADERS=%llu\nPACK_PAYLOAD=%llu\nPACK_RETIRES=%llu\n",pe,pm,pp,ep,hdr,pl,ret);
#if defined(QB_QUEUEBIO)||defined(QB_QUEUEMULTI)||defined(QB_PACKED)||defined(QB_HIGHWATER)||defined(QB_FUSE)||defined(QB_HIGHFUSE)||defined(QB_PREPARED)||defined(QB_HIGHPREP)
 /* Already checked exact queue counters and direct/packed accounting. */
#elif defined(QB_QUEUE)
 ck(found==1&&gfound==1&&bfound==1&&qfound==1&&mfound==(FILES==2)&&terminal==0&&max_ready<=16&&max_active<=16,"queue counters exact bounded");
#elif defined(QB_PAIR)
 ck(found==1&&gfound==1&&bfound==1&&qfound==0&&mfound==(FILES==2)&&groups==committed&&members==2*groups,"actual pair counters");
#elif defined(QB_V3)
 ck(found==1&&!gfound&&!bfound&&!qfound&&!mfound&&!groups&&!members,"v3 singleton counters");
#else
 ck(!found&&!gfound&&!bfound&&!qfound&&!mfound&&!groups&&!members,"native no private counters");
#endif
 printf("EPOCH_GROUPS=%llu\nEPOCH_MEMBERS=%llu\nMULTIOWNER_GROUPS=%llu\nBUNDLE_GROUPS=%llu\nBUNDLE_LARGE=%llu\nGROUP_PAIRS=%llu\nGROUP_ATTEMPTED=%llu\nGROUP_COMMITTED=%llu\nGROUP_UNMERGED=%llu\nGROUP_SOLO=%llu\n",groups,members,multi,bundles,large,pairs,attempted,committed,unmerged,solo);
 for(int i=0;i<8;i++)printf("QH%d=%llu\n",i+1,h[i]);
 printf("QUEUE_FALLBACK=%llu\nQUEUE_TERMINAL=%llu\nMAX_READY=%u\nMAX_ACTIVE=%u\nTICKET_WAITS=%llu\n",fallback,terminal,max_ready,max_active,waits);}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"guest proc");baseline();
#ifdef QB_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native writer");
#else
 module("/rust_ntfs.ko");
#ifdef QB_V3
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE),"v3 singleton control");
#elif defined(QB_PREPARED)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_redo_packed_fuse,experimental_redo_packed_prepared_fuse,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual packed prepared N queue");
#elif defined(QB_HIGHPREP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_redo_packed_highwater,experimental_redo_packed_fuse,experimental_redo_packed_prepared_fuse,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual packed highwater prepared N queue");
#elif defined(QB_FUSE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_redo_packed_fuse,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual packed fused N queue");
#elif defined(QB_HIGHFUSE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_redo_packed_highwater,experimental_redo_packed_fuse,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual packed highwater fused N queue");
#elif defined(QB_HIGHWATER)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_redo_packed_highwater,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual packed highwater N queue");
#elif defined(QB_PACKED)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_packed,experimental_group_commit,experimental_redo_epoch_queue" MULTI),"actual same-anchor packed N queue");
#elif defined(QB_QUEUEBIO)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_group_commit,experimental_redo_log_bio,experimental_redo_epoch_queue" MULTI),"actual N queue direct sequential payload BIO");
#elif defined(QB_QUEUEMULTI)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_group_commit,experimental_redo_log_bio,experimental_redo_log_bio_multi,experimental_redo_epoch_queue" MULTI),"actual N queue vector direct payload BIO");
#elif defined(QB_PAIR)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_group_commit,experimental_redo_epoch_bundle" MULTI),"static pair bundle control");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_group_commit,experimental_redo_epoch_bundle,experimental_redo_epoch_queue" MULTI),"actual N queue bundle");
#endif
#endif
 int fds[N];for(int i=0;i<N;i++){fds[i]=open(names[owner(i)],O_RDWR|O_DSYNC);ck(fds[i]>=0,"original O_DSYNC FD");}verify_paths();ck(!syncfs(fds[0]),"prior warm read and sync");timed(fds,0,"FIRST");timed(fds,1,"WARM");
 unsigned long long ack[N*REPEAT],writes[N*REPEAT];struct io_stats before=iostats();unsigned long long start=now();
 for(int i=0;i<REPEAT;i++){struct sample q=launch(fds,i+2);memcpy(ack+i*N,q.ack,sizeof(q.ack));memcpy(writes+i*N,q.write,sizeof(q.write));}
 unsigned long long written=now();unsigned long long drain=now();int closing=0;for(int i=0;i<N;i++)closing|=close(fds[i]);int u=umount("/mnt");unsigned long long end=now();struct io_stats after=iostats();ck(!closing&&!u&&monotonic(before,after),"all repeated writes plus durable clean final drain");apply_expected();
 printf("SUSTAIN_WRITE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\nSUSTAIN_WRITE_IOS=%llu\nSUSTAIN_WRITE_SECTORS=%llu\nSUSTAIN_FLUSH_IOS=%llu\n",written-start,end-drain,written-start+end-drain,after.w-before.w,after.sectors-before.sectors,after.flush-before.flush);lat("SUSTAIN","ACK",ack,N*REPEAT);lat("SUSTAIN","PWRITE",writes,N*REPEAT);stats();
#ifdef QB_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final drain");verify_paths();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}
