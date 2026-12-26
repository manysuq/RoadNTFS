/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual ordinary redo/native matched guest benchmark. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#define LOG_SIZE ((2+8*34)*B)
#ifdef RB_MIXED
#define SUSTAIN 64
#else
#define SUSTAIN 16
#endif
#if defined(FRAG_READ_GROUP) && defined(FRAG_GROUP)
#define JOURNAL_OPTIONS "experimental_journal,experimental_batch_data,experimental_batch_old_data"
#elif defined(FRAG_READ_GROUP)
#define JOURNAL_OPTIONS "experimental_journal,experimental_batch_old_data"
#elif defined(FRAG_GROUP)
#define JOURNAL_OPTIONS "experimental_journal,experimental_batch_data"
#else
#define JOURNAL_OPTIONS "experimental_journal"
#endif
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],buf[SIZE],first[SIZE],second[SIZE];
static void stop(int good){printf("REDO_BENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected[i]=(unsigned char)((i*17+9)%251+1);first[i]=(unsigned char)((i*29+17)%251+1);second[i]=(unsigned char)((i*37+41)%251+1);}}
static void __attribute__((unused)) verify_fd(int fd,const unsigned char*want){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact logical/allocated size");ck(pread(fd,buf,sizeof(buf),0)==SIZE&&!memcmp(buf,want,SIZE),"complete exact logical payload");ck(pread(fd,buf,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) verify_path(const unsigned char*want){int fd=open(path,O_RDONLY);ck(fd>=0,"open ordinary native file");verify_fd(fd,want);close(fd);}
static void __attribute__((unused)) native(const unsigned char*want){module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"fresh stock native RO remount");verify_path(want);ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static unsigned long long __attribute__((unused)) now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush,read_ms,write_ms,flush_ms;};
static struct io_stats __attribute__((unused)) iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15],.read_ms=v[3],.write_ms=v[7],.flush_ms=v[16]};fclose(f);return out;}}fclose(f);stop(0);return out;}
static void __attribute__((unused)) timed(int fd,const char*phase,const unsigned char*payload){
 struct io_stats io0=iostats();unsigned long long start=now();int rc=pwrite(fd,payload,SIZE,0)==SIZE?0:-1;unsigned long long op=now();if(!rc)rc=fsync(fd);unsigned long long fs=now();if(!rc)rc=syncfs(fd);unsigned long long end=now();struct io_stats io1=iostats();
 ck(!rc,"successful full-size pwrite plus fsync/syncfs");ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush&&io1.read_ms>=io0.read_ms&&io1.write_ms>=io0.write_ms&&io1.flush_ms>=io0.flush_ms,"monotonic block stats");
 printf("%s_TOTAL_NS=%llu\n%s_PWRITE_NS=%llu\n%s_FSYNC_NS=%llu\n%s_SYNCFS_NS=%llu\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n%s_READ_IO_MS=%llu\n%s_WRITE_IO_MS=%llu\n%s_FLUSH_IO_MS=%llu\n",phase,end-start,phase,op-start,phase,fs-op,phase,end-fs,phase,io1.r-io0.r,phase,io1.w-io0.w,phase,io1.sectors-io0.sectors,phase,io1.flush-io0.flush,phase,io1.read_ms-io0.read_ms,phase,io1.write_ms-io0.write_ms,phase,io1.flush_ms-io0.flush_ms);
 verify_fd(fd,payload);
}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);
 ck(!mount("proc","/proc","proc",0,NULL),"disk statistics proc");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 baseline();
#ifdef RB_PREP
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native prep RW");
 const char *j="/mnt/.rustntfs-journal";
 ck(!unlink(j),"remove old zero private anchor from disposable clone");
 int jfd=open(j,O_CREAT|O_EXCL|O_WRONLY,0600);ck(jfd>=0,"create new contiguous candidate");
 static unsigned char zero[LOG_SIZE];ck(write(jfd,zero,sizeof(zero))==sizeof(zero),"create fully initialized new redo anchor");
 ck(!fsync(jfd)&&!syncfs(jfd),"durable anchor");close(jfd);
 verify_path(expected);ck(!umount("/mnt"),"native seed prepared");stop(1);
#else
#ifdef RB_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW");
#else
 module("/rust_ntfs.ko");
#if defined(RB_LOGBIO)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_log_bio"),"actual direct log BIO payload completion");
#elif defined(RB_FUA)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_marker_fua"),"actual equivalent PREFLUSH/FUA marker BIO");
#elif defined(RB_BORROW)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_borrow_input"),"actual async redo borrowed writer workspace");
#elif defined(RB_MERGE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"),"actual async redo merged final-home checkpoint");
#elif defined(RB_OVERLAP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint"),"actual async redo overlapping checkpoint");
#elif defined(RB_BATCH)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload"),"actual async redo with batched descriptor/payload");
#elif defined(RB_BOTH)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence"),"actual async redo with both opt-ins");
#elif defined(RB_COALESCE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_coalesce_checkpoint"),"actual async redo with coalescing");
#elif defined(RB_FENCE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init,experimental_redo_commit_fence"),"actual async redo with ACK fence");
#elif defined(RB_ASYNC)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init"),"actual async redo RW");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_init"),"actual synchronous redo RW");
#endif
#endif
 int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"same O_DSYNC ordinary FD");
 verify_fd(fd,expected);ck(!syncfs(fd),"prior warm data and sync");
 timed(fd,"FIRST",first);timed(fd,"WARM",second);
#ifdef RB_MIXED
 memcpy(expected,second,SIZE);
#endif
 struct io_stats before=iostats();
 unsigned long long start=now();int success=1;
 for(int i=0;i<SUSTAIN;i++){
#ifdef RB_MIXED
    int seq=i+1;size_t off,n;
    if(i%8<4){n=SIZE/4;off=(size_t)(i%4)*n;}else{n=B;off=(size_t)(seq%32)*B;}
    for(size_t j=0;j<n;j++)buf[j]=(unsigned char)((seq*53+j*19+(j>>8)*7)%251+1);
    if(pwrite(fd,buf,n,off)!=(ssize_t)n||fsync(fd)||syncfs(fd)){success=0;break;}
    memcpy(expected+off,buf,n);
#else
    const unsigned char*p=(i%2)?second:first;
    if(pwrite(fd,p,SIZE,0)!=SIZE||fsync(fd)||syncfs(fd)){success=0;break;}
#endif
 }
 unsigned long long written=now();
 ck(success,"all sustained ordinary write/fsync/syncfs");
 unsigned long long drain_start=now();
 int closed=close(fd),unmounted=umount("/mnt");
 unsigned long long end=now();struct io_stats after=iostats();
 ck(!closed&&!unmounted,"durable clean writer unmount / final drain");
 printf("SUSTAIN_WRITE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\nSUSTAIN_WRITE_IOS=%llu\nSUSTAIN_WRITE_SECTORS=%llu\nSUSTAIN_FLUSH_IOS=%llu\n",written-start,end-drain_start,written-start+end-drain_start,after.w-before.w,after.sectors-before.sectors,after.flush-before.flush);
 unsigned long long skipped=0,appends=0,acks=0,prefixes=0,suffix=0,waits=0,omitted=0,batches=0,full=0,partial=0,scratch=0,fua=0;
 int kfd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);int found=0,merged=0,borrowed=0,fua_found=0;
 if(kfd>=0){char line[2048];ssize_t a;while((a=read(kfd,line,sizeof(line)-1))>0){line[a]=0;char*p=strstr(line,"RNTFS_REDO_CHECKPOINT skipped=");if(p)sscanf(p,"RNTFS_REDO_CHECKPOINT skipped=%llu",&skipped);p=strstr(line,"RNTFS_REDO_OVERLAP appends=");if(p){ck(sscanf(p,"RNTFS_REDO_OVERLAP appends=%llu home_acks=%llu prefixes=%llu suffix=%llu waits=%llu",&appends,&acks,&prefixes,&suffix,&waits)==5,"actual overlap counters");found++;}p=strstr(line,"RNTFS_REDO_MERGED omitted=");if(p){ck(sscanf(p,"RNTFS_REDO_MERGED omitted=%llu batches=%llu",&omitted,&batches)==2,"actual durable merged counters");merged++;}p=strstr(line,"RNTFS_REDO_BORROW full=");if(p){ck(sscanf(p,"RNTFS_REDO_BORROW full=%llu partial=%llu scratch=%llu",&full,&partial,&scratch)==3,"actual borrowed writer counters");borrowed++;}p=strstr(line,"RNTFS_REDO_FUA_MARKERS count=");if(p){ck(sscanf(p,"RNTFS_REDO_FUA_MARKERS count=%llu",&fua)==1,"actual durable FUA marker count");fua_found++;}}close(kfd);}
#if defined(RB_OVERLAP) || defined(RB_MERGE) || defined(RB_BORROW) || defined(RB_FUA) || defined(RB_LOGBIO)
 ck(found==1&&appends>=acks,"one overlap summary");
#else
 ck(found==0,"ordinary mode no overlap summary");
#endif
#if defined(RB_MERGE) || defined(RB_BORROW) || defined(RB_FUA) || defined(RB_LOGBIO)
 ck(merged==1&&batches>0,"one durable merged summary");
#else
 ck(merged==0,"ordinary mode no merged summary");
#endif
#ifdef RB_BORROW
 ck(borrowed==1&&full>0,"one actual borrowed writer summary");
#else
 ck(borrowed==0,"ordinary mode no borrowed summary");
#endif
#ifdef RB_FUA
 ck(fua_found==1&&fua==SUSTAIN+2,"actual durable FUA marker completions for every write");
#else
 ck(fua_found==0,"ordinary mode no FUA marker summary");
#endif
 printf("SKIPPED=%llu\nOVERLAP_APPENDS=%llu\nOVERLAP_HOME_ACKS=%llu\nOVERLAP_PREFIXES=%llu\nOVERLAP_SUFFIX=%llu\nOVERLAP_WAITS=%llu\nMERGED_OMITTED=%llu\nMERGED_BATCHES=%llu\nBORROW_FULL=%llu\nBORROW_PARTIAL=%llu\nBORROW_SCRATCH=%llu\nFUA_MARKERS=%llu\n",skipped,appends,acks,prefixes,suffix,waits,omitted,batches,full,partial,scratch,fua);
 unsigned long long spans=0,blocks=0,fallback=0,failed=0;int lf=0;kfd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kfd>=0,"read actual log BIO counts");
 {char line[2048];ssize_t a;while((a=read(kfd,line,sizeof(line)-1))>0){line[a]=0;char*p=strstr(line,"RNTFS_REDO_LOG_BIO spans=");if(p){ck(sscanf(p,"RNTFS_REDO_LOG_BIO spans=%llu blocks=%llu fallback=%llu failed=%llu",&spans,&blocks,&fallback,&failed)==4,"actual direct log counts");lf++;}}close(kfd);}
#ifdef RB_LOGBIO
 ck(lf==1&&spans+fallback==SUSTAIN+2&&!failed,"every original descriptor/payload accounted");
#else
 ck(!lf&&!spans&&!blocks&&!fallback&&!failed,"ordinary control no direct log completions");
#endif
 printf("LOG_BIO_SPANS=%llu\nLOG_BIO_BLOCKS=%llu\nLOG_BIO_FALLBACK=%llu\nLOG_BIO_FAILED=%llu\n",spans,blocks,fallback,failed);
#ifdef RB_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust writer");
#endif
#ifdef RB_MIXED
 native(expected);stop(1);
#else
 native(second);stop(1);
#endif
#endif
}
