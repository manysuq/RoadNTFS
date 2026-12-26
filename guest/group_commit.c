/* SPDX-License-Identifier: GPL-2.0-only */
/* Real two-caller synchronous ordinary overwrite group; private QEMU only. */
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
#define HALF (SIZE/2)
#ifdef GC_REDO
#ifdef GC_REDO_FUA
#define REDO_FUA_OPTIONS ",experimental_redo_marker_fua"
#else
#define REDO_FUA_OPTIONS ""
#endif
#ifdef GC_REDO_BORROW
#define REDO_OVERLAP_OPTIONS ",experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_borrow_input"
#elif defined(GC_REDO_MERGE)
#define REDO_OVERLAP_OPTIONS ",experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint"
#elif defined(GC_REDO_OVERLAP)
#define REDO_OVERLAP_OPTIONS ",experimental_redo_overlap_checkpoint"
#else
#define REDO_OVERLAP_OPTIONS ""
#endif
#define REDO_LIVE_OPTIONS "experimental_redo_async,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload" REDO_OVERLAP_OPTIONS REDO_FUA_OPTIONS
#define BASE_OPTIONS "experimental_redo_async_init,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload" REDO_OVERLAP_OPTIONS REDO_FUA_OPTIONS
#else
#define BASE_OPTIONS "experimental_journal,experimental_batch_data,experimental_batch_old_data"
#endif
#ifdef GC_ADAPTIVE
#define OPTIONS BASE_OPTIONS ",experimental_adaptive_group_commit"
#elif defined(GC_GROUPED)
#define OPTIONS BASE_OPTIONS ",experimental_group_commit"
#else
#define OPTIONS BASE_OPTIONS
#endif
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],buf[SIZE],first[SIZE],last[SIZE];
static unsigned char wanted[SIZE] __attribute__((unused));
static int quiet;
static void stop(int good){printf("GROUP_COMMIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}if(!quiet)printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){
#ifdef GC_REDO_FUA
 /* Kernel printk can split a serial userspace marker. Repeat only the
  * observation, without any further filesystem operation. */
 for(;;){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);usleep(20000);}
#else
 puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();
#endif
}
static void baseline(void){for(size_t i=0;i<SIZE;i++){expected[i]=(unsigned char)((i*17+9)%251+1);first[i]=(unsigned char)((i*29+17)%251+1);last[i]=(unsigned char)((i*37+41)%251+1);}}
static void verify_fd(int fd,const unsigned char*want){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact logical/allocated size");ck(pread(fd,buf,sizeof(buf),0)==SIZE&&!memcmp(buf,want,SIZE),"complete exact logical payload");ck(pread(fd,buf,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) native(const unsigned char*want){module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"fresh stock native RO");int fd=open(path,O_RDONLY);ck(fd>=0,"native file open");verify_fd(fd,want);close(fd);ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush;};
static struct io_stats iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}}fclose(f);stop(0);return out;}
struct request {
 int fd; size_t off,n; const unsigned char *data; pthread_barrier_t *barrier;
 ssize_t result; int err,fsync_rc,syncfs_rc; unsigned long long start,write_end,end;
};
static void *worker(void *opaque){
 struct request *r=opaque;int q=pthread_barrier_wait(r->barrier);
 if(q!=0&&q!=PTHREAD_BARRIER_SERIAL_THREAD){r->err=EIO;r->result=-1;return NULL;}
 r->start=now();r->result=pwrite(r->fd,r->data+r->off,r->n,(off_t)r->off);r->err=r->result<0?errno:0;r->write_end=now();
#if !defined(GC_SUCCESS_CUT) || defined(GC_REDO)
 if(r->result==(ssize_t)r->n){r->fsync_rc=fsync(r->fd);r->syncfs_rc=syncfs(r->fd);}
#endif
 r->end=now();return NULL;
}
static void __attribute__((unused)) pair(int fd,int fd2,const char *phase,const unsigned char *data,size_t off0,size_t n0,size_t off1,size_t n1,int should_fail){
 pthread_barrier_t b;pthread_t threads[2];
 struct request r[2]={
   {.fd=fd,.off=off0,.n=n0,.data=data,.barrier=&b},
   {.fd=fd2,.off=off1,.n=n1,.data=data,.barrier=&b},
 };
 ck(!pthread_barrier_init(&b,NULL,3),"init genuine two-caller barrier");
 ck(!pthread_create(&threads[0],NULL,worker,&r[0]),"start first independent pwrite caller");
 ck(!pthread_create(&threads[1],NULL,worker,&r[1]),"start second independent pwrite caller");
 struct io_stats io0=iostats();int q=pthread_barrier_wait(&b);ck(q==0||q==PTHREAD_BARRIER_SERIAL_THREAD,"release both actual callers");
 ck(!pthread_join(threads[0],NULL)&&!pthread_join(threads[1],NULL),"both synchronous callers returned");
 struct io_stats io1=iostats();ck(!pthread_barrier_destroy(&b),"barrier destroyed");
 if(should_fail){ck(r[0].result<0&&r[0].err==EIO&&r[1].result<0&&r[1].err==EIO,"both attempted synchronous writers return EIO");return;}
 for(int i=0;i<2;i++)ck(r[i].result==(ssize_t)r[i].n&&!r[i].fsync_rc&&!r[i].syncfs_rc,"individual exact synchronous pwrite and requested durability calls");
 ck(lseek(fd,0,SEEK_CUR)==0&&lseek(fd2,0,SEEK_CUR)==0,"independent pwrite leaves open file positions unchanged");
 unsigned long long start=r[0].start<r[1].start?r[0].start:r[1].start;
 unsigned long long end=r[0].end>r[1].end?r[0].end:r[1].end;
 ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush,"monotonic block stats");
 if(!quiet)printf("%s_TOTAL_NS=%llu\n%s_A_PWRITE_NS=%llu\n%s_B_PWRITE_NS=%llu\n%s_A_TOTAL_NS=%llu\n%s_B_TOTAL_NS=%llu\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n",
   phase,end-start,phase,r[0].write_end-r[0].start,phase,r[1].write_end-r[1].start,phase,r[0].end-r[0].start,phase,r[1].end-r[1].start,
   phase,io1.r-io0.r,phase,io1.w-io0.w,phase,io1.sectors-io0.sectors,phase,io1.flush-io0.flush);
}
static void __attribute__((unused)) solo(int fd,const char *phase,const unsigned char *data){
 struct io_stats io0=iostats();unsigned long long start=now();ssize_t rc=pwrite(fd,data,HALF,0);unsigned long long w=now();int fr=fsync(fd),sr=syncfs(fd);unsigned long long end=now();struct io_stats io1=iostats();
 ck(rc==HALF&&!fr&&!sr,"single caller exact pwrite/fsync/syncfs");
 ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush,"monotonic single block stats");
 printf("%s_TOTAL_NS=%llu\n%s_A_PWRITE_NS=%llu\n%s_B_PWRITE_NS=0\n%s_A_TOTAL_NS=%llu\n%s_B_TOTAL_NS=0\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n",
   phase,end-start,phase,w-start,phase,phase,end-start,phase,phase,io1.r-io0.r,phase,io1.w-io0.w,phase,io1.sectors-io0.sectors,phase,io1.flush-io0.flush);
}
static void __attribute__((unused)) failed_pair_ring(void){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"actual paired failure from guest kernel ring");char line[4096];ssize_t n;int found=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *p=strstr(line,"RNTFS_GROUP_FAILED bytes=");if(p){size_t bytes=0;ssize_t err=0;ck(sscanf(p,"RNTFS_GROUP_FAILED bytes=%zu err=%zd",&bytes,&err)==2&&bytes==SIZE&&err==-EIO,"actual combined 128 KiB transaction failed");found++;}}
 ck(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK)&&found==1,"one attempted failed group (not independent fallback)");close(fd);
}
static void __attribute__((unused)) four_callers(int fd,const unsigned char *data){
 pthread_barrier_t b;pthread_t threads[4];struct request r[4]={0};
 ck(!pthread_barrier_init(&b,NULL,5),"four-caller concurrent queue stress");
 for(int i=0;i<4;i++){r[i]=(struct request){.fd=fd,.off=(size_t)i*SIZE/4,.n=SIZE/4,.data=data,.barrier=&b};ck(!pthread_create(&threads[i],NULL,worker,&r[i]),"start independent quarter write");}
 int q=pthread_barrier_wait(&b);ck(q==0||q==PTHREAD_BARRIER_SERIAL_THREAD,"release four actual callers");
 for(int i=0;i<4;i++){ck(!pthread_join(threads[i],NULL),"join independent caller");ck(r[i].result==(ssize_t)r[i].n&&!r[i].fsync_rc&&!r[i].syncfs_rc,"quarter exact durable result");}
 ck(!pthread_barrier_destroy(&b)&&lseek(fd,0,SEEK_CUR)==0,"four-caller independent positions/stable queue");
}
static void __attribute__((unused)) stats(void){
 unsigned long long pairs=0,attempted=0,committed=0,unmerged=0,solo_n=0,direct=0,learned=0,hint=0;
#if defined(GC_GROUPED) || defined(GC_ADAPTIVE)
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual group counters from guest kernel ring");char line[4096];ssize_t n;int found=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *p=strstr(line,"RNTFS_GROUP pairs=");if(p){int n=sscanf(p,"RNTFS_GROUP pairs=%llu attempted=%llu committed=%llu unmerged=%llu solo=%llu adaptive_direct=%llu adaptive_learned=%llu adaptive_hint=%llu",&pairs,&attempted,&committed,&unmerged,&solo_n,&direct,&learned,&hint);ck(n==5||n==8,"exact group counters");found++;}}
 ck(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK)&&found==1,"one mount group summary");close(fd);
 ck(pairs==attempted+unmerged&&attempted>=committed,"group counters consistent");
#endif
 printf("GROUP_PAIRS=%llu\nGROUP_ATTEMPTED=%llu\nGROUP_COMMITTED=%llu\nGROUP_UNMERGED=%llu\nGROUP_SOLO=%llu\nADAPTIVE_DIRECT=%llu\nADAPTIVE_LEARNED=%llu\nADAPTIVE_HINT=%llu\n",pairs,attempted,committed,unmerged,solo_n,direct,learned,hint);
#ifdef GC_REDO
 unsigned long long appends=0,acks=0,prefixes=0,suffix=0,waits=0,omitted=0,batches=0,full=0,partial=0,scratch=0,fua=0;
#ifdef GC_REDO_OVERLAP
 int ofd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(ofd>=0,"read actual overlap counters");char ol[4096];ssize_t on;int ofound=0,merged=0,borrowed=0,fua_found=0;
 while((on=read(ofd,ol,sizeof(ol)-1))>0){ol[on]=0;char *p=strstr(ol,"RNTFS_REDO_OVERLAP appends=");if(p){ck(sscanf(p,"RNTFS_REDO_OVERLAP appends=%llu home_acks=%llu prefixes=%llu suffix=%llu waits=%llu",&appends,&acks,&prefixes,&suffix,&waits)==5,"exact overlap stats");ofound++;}p=strstr(ol,"RNTFS_REDO_MERGED omitted=");if(p){ck(sscanf(p,"RNTFS_REDO_MERGED omitted=%llu batches=%llu",&omitted,&batches)==2,"exact durable merged stats");merged++;}p=strstr(ol,"RNTFS_REDO_BORROW full=");if(p){ck(sscanf(p,"RNTFS_REDO_BORROW full=%llu partial=%llu scratch=%llu",&full,&partial,&scratch)==3,"exact borrowed writer stats");borrowed++;}p=strstr(ol,"RNTFS_REDO_FUA_MARKERS count=");if(p){ck(sscanf(p,"RNTFS_REDO_FUA_MARKERS count=%llu",&fua)==1,"exact FUA marker stats");fua_found++;}}
 ck(on<0&&(errno==EAGAIN||errno==EWOULDBLOCK)&&ofound==1&&appends>=acks,"one overlap summary");close(ofd);
#ifdef GC_REDO_MERGE
 ck(merged==1&&batches>0,"one actual merged summary");
#else
 ck(merged==0,"no merged summary");
#endif
#ifdef GC_REDO_BORROW
 ck(borrowed==1&&full>0,"one borrowed writer summary");
#else
 ck(borrowed==0,"no borrowed writer summary");
#endif
#ifdef GC_REDO_FUA
 ck(fua_found==1&&fua>0,"one durable FUA marker summary");
#else
 ck(fua_found==0,"no FUA marker summary");
#endif
#endif
 printf("OVERLAP_APPENDS=%llu\nOVERLAP_HOME_ACKS=%llu\nOVERLAP_PREFIXES=%llu\nOVERLAP_SUFFIX=%llu\nOVERLAP_WAITS=%llu\nMERGED_OMITTED=%llu\nMERGED_BATCHES=%llu\nBORROW_FULL=%llu\nBORROW_PARTIAL=%llu\nBORROW_SCRATCH=%llu\nFUA_MARKERS=%llu\n",appends,acks,prefixes,suffix,waits,omitted,batches,full,partial,scratch,fua);
#endif
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"proc");ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");baseline();
#if defined(GC_RECOVER_OLD) || defined(GC_RECOVER_NEW)
 module("/rust_ntfs.ko");
#ifdef GC_REDO
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo"),"independent synchronous redo recovery");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"original exact prior module serial journal mount");
#endif
#ifdef GC_RECOVER_NEW
 const unsigned char *want=first;
#else
 const unsigned char *want=expected;
#endif
 int fd=open(path,O_RDONLY);ck(fd>=0,"open recovered file");verify_fd(fd,want);close(fd);ck(!umount("/mnt"),"old module clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload prior module");native(want);stop(1);
#elif defined(GC_REDO_OPTIONS)
 module("/rust_ntfs.ko");mkdir("/mnt2",0755);
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_init,experimental_group_commit")<0&&errno==EINVAL,"synchronous redo grouping refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,BASE_OPTIONS ",experimental_group_commit,experimental_adaptive_group_commit")<0&&errno==EINVAL,"mutually exclusive redo grouping refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,BASE_OPTIONS ",experimental_group_commit,experimental_batch_data")<0&&errno==EINVAL,"old batch flags refused in redo mode");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,BASE_OPTIONS ",experimental_group_commit"),"explicit asynchronous redo group mount");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,REDO_LIVE_OPTIONS)<0&&errno==EBUSY,"same live SB may not switch off grouping");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,REDO_LIVE_OPTIONS ",experimental_adaptive_group_commit")<0&&errno==EBUSY,"same live SB may not switch group policy");
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,REDO_LIVE_OPTIONS ",experimental_group_commit"),"same live SB identical policy allowed");
 ck(!umount("/mnt2"),"detach second identical mount");
 int fd=open(path,O_RDONLY);ck(fd>=0,"unchanged target");verify_fd(fd,expected);close(fd);ck(!umount("/mnt"),"group options clean unmount");stats();ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(GC_ADAPTIVE_OPTIONS)
 module("/rust_ntfs.ko");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_adaptive_group_commit")<0&&(errno==EINVAL||errno==EROFS),"adaptive requires journal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite,experimental_adaptive_group_commit")<0&&(errno==EINVAL||errno==EROFS),"adaptive not unlogged");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,"experimental_journal,experimental_adaptive_group_commit")<0&&(errno==EINVAL||errno==EROFS),"adaptive not RO");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_adaptive_group_commit=1")<0&&errno==EINVAL,"valued adaptive refusal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_group_commit,experimental_adaptive_group_commit")<0&&errno==EINVAL,"mutually exclusive grouping policy");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_adaptive_group_commit"),"explicit adaptive independent mount");
 int fd=open(path,O_RDONLY);ck(fd>=0,"untouched file");verify_fd(fd,expected);close(fd);ck(!umount("/mnt"),"adaptive option unmount");stats();ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(GC_OPTIONS)
 module("/rust_ntfs.ko");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_group_commit")<0&&(errno==EINVAL||errno==EROFS),"group requires journal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite,experimental_group_commit")<0&&(errno==EINVAL||errno==EROFS),"group cannot use unlogged writer");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,"experimental_journal,experimental_group_commit")<0&&(errno==EINVAL||errno==EROFS),"group cannot request RO");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_group_commit=1")<0&&errno==EINVAL,"valued group flag refusal");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_group_commit"),"explicit independent group mount");
 int fd=open(path,O_RDONLY);ck(fd>=0,"open untouched target");verify_fd(fd,expected);close(fd);ck(!umount("/mnt"),"group option unmount");stats();ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#else
#ifdef GC_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW");
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"explicit journal mount " OPTIONS);
#endif
#ifdef GC_SYNC
 int fd=open(path,O_RDWR|O_SYNC);ck(fd>=0,"shared ordinary O_SYNC FD");
#else
 int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"shared ordinary O_DSYNC FD");
#endif
#if defined(GC_ADAPTIVE) && defined(GC_FAIL)
 /* This explicit old-data READ fault must reach the actual journal
  * capture, not a preliminary whole-file pread. Shape only until cut. */
 struct stat prime_st;ck(!fstat(fd,&prime_st)&&prime_st.st_size==SIZE&&prime_st.st_blocks==SIZE/512,"ordinary target without pre-read");
#else
 verify_fd(fd,expected);
#endif
 ck(!syncfs(fd),"prior synced");
#if defined(GC_ADAPTIVE) && (defined(GC_FAIL) || defined(GC_SUCCESS_CUT))
 /* Two cold overlapping ordinary calls write the existing bytes and
  * teach the hint. Their physical targets are not the later fault sector. */
 pair(fd,fd,"PRIME",expected,0,B,B,B,0);
#ifndef GC_FAIL
 verify_fd(fd,expected);
#endif
#endif
#ifdef GC_FAIL
 pair(fd,fd,"FAIL",first,0,HALF,HALF,HALF,1);failed_pair_ring();
 ck(pwrite(fd,first,1,0)<0&&errno==EIO,"original write failure latch");cut();
#elif defined(GC_SUCCESS_CUT)
 /* Legacy cuts use O_DSYNC alone; redo cuts additionally complete
  * both explicit durability fences. Raw markers prove actual group. */
 pair(fd,fd,"COMMITTED",first,0,HALF,HALF,HALF,0);
 puts("BOTH_SYNCHRONOUS_PWRITE_SUCCEEDED");
#ifdef GC_REDO
 verify_fd(fd,first);puts("BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED");
#endif
 cut();
#elif defined(GC_PRIME)
 /* Independent serial reference: same two old-byte writes as adaptive
  * cold priming, generation advances but nonjournal image unchanged. */
 pair(fd,fd,"PRIME",expected,0,B,B,B,0);verify_fd(fd,expected);memcpy(wanted,expected,SIZE);
#elif defined(GC_BURST)
 /* Cold pair learns, second pair groups. Two finite hint credits may
  * rendezvous despite singleton, then cold direct. Teach a second
  * burst, complete a group, and let the next hint expire. */
 pair(fd,fd,"COLD",expected,0,HALF,HALF,HALF,0);verify_fd(fd,expected);
 pair(fd,fd,"HOT",first,0,HALF,HALF,HALF,0);verify_fd(fd,first);
 for(int i=0;i<3;i++){solo(fd,"POST_SOLO",first);verify_fd(fd,first);}
 pair(fd,fd,"COLD2",first,0,HALF,HALF,HALF,0);verify_fd(fd,first);
 pair(fd,fd,"HOT2",last,0,HALF,HALF,HALF,0);verify_fd(fd,last);
 usleep(150000);solo(fd,"EXPIRED",last);verify_fd(fd,last);memcpy(wanted,last,SIZE);
#elif defined(GC_STRESS)
 for(int i=0;i<12;i++){
  const unsigned char *p=i%2?last:first;
  pair(fd,fd,"STRESS",p,0,HALF,HALF,HALF,0);verify_fd(fd,p);
 }
 four_callers(fd,first);verify_fd(fd,first);memcpy(wanted,first,SIZE);
#elif defined(GC_PARTIAL)
 memcpy(wanted,expected,SIZE);const size_t off[]={17,B-23,19*B+101,SIZE-4097};
 const size_t len[]={41,2*B+41,9*B+19,4097};
 for(size_t i=0;i<sizeof(off)/sizeof(off[0]);i++){
  ck(pwrite(fd,first+off[i],len[i],off[i])==(ssize_t)len[i]&&!fsync(fd)&&!syncfs(fd),"unaligned fallback exact durable");
  memcpy(wanted+off[i],first+off[i],len[i]);verify_fd(fd,wanted);
 }
 ck(pwrite(fd,first,0,0)==0&&lseek(fd,0,SEEK_CUR)==0,"zero length and file position unchanged");
#elif defined(GC_SOLO)
 solo(fd,"FIRST",first);memcpy(wanted,expected,SIZE);memcpy(wanted,first,HALF);verify_fd(fd,wanted);
 solo(fd,"WARM",last);memcpy(wanted,last,HALF);verify_fd(fd,wanted);
#elif defined(GC_NONADJ)
 pair(fd,fd,"FIRST",first,0,HALF/2,SIZE-HALF/2,HALF/2,0);
 memcpy(wanted,expected,SIZE);memcpy(wanted,first,HALF/2);memcpy(wanted+SIZE-HALF/2,first+SIZE-HALF/2,HALF/2);verify_fd(fd,wanted);
 pair(fd,fd,"WARM",last,0,HALF/2,SIZE-HALF/2,HALF/2,0);
 memcpy(wanted,last,HALF/2);memcpy(wanted+SIZE-HALF/2,last+SIZE-HALF/2,HALF/2);verify_fd(fd,wanted);
#elif defined(GC_DIFFERENT)
 int fd2=open(path,O_RDWR|O_DSYNC);ck(fd2>=0,"second independent file open");
 pair(fd,fd2,"FIRST",first,0,HALF,HALF,HALF,0);verify_fd(fd,first);
 pair(fd,fd2,"WARM",last,0,HALF,HALF,HALF,0);verify_fd(fd,last);memcpy(wanted,last,SIZE);close(fd2);
#else
 pair(fd,fd,"FIRST",first,0,HALF,HALF,HALF,0);verify_fd(fd,first);
 pair(fd,fd,"WARM",last,0,HALF,HALF,HALF,0);verify_fd(fd,last);memcpy(wanted,last,SIZE);
#endif
#ifdef GC_REDO_SUSTAIN
 /* Actual repeated adjacent requests with identical per-call fences.
  * Wall time includes thread launch/join and final durable unmount. */
 struct io_stats before=iostats();unsigned long long start=now();quiet=1;
 for(int i=0;i<16;i++)pair(fd,fd,"SUSTAIN_PAIR",(i&1)?last:first,0,HALF,HALF,HALF,0);
 unsigned long long written=now();int close_rc=close(fd),umount_rc=umount("/mnt");
 unsigned long long end=now();quiet=0;struct io_stats after=iostats();
 ck(!close_rc&&!umount_rc,"full sustained clean drain");
 ck(after.w>=before.w&&after.sectors>=before.sectors&&after.flush>=before.flush,"sustained monotonic stats");
 printf("SUSTAIN_WRITE_NS=%llu\nDRAIN_NS=%llu\nSUSTAIN_TOTAL_NS=%llu\nSUSTAIN_WRITE_IOS=%llu\nSUSTAIN_WRITE_SECTORS=%llu\nSUSTAIN_FLUSH_IOS=%llu\n",written-start,end-written,end-start,after.w-before.w,after.sectors-before.sectors,after.flush-before.flush);
#else
 close(fd);ck(!umount("/mnt"),"clean writer unmount");
#endif
 stats();
#ifdef GC_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust writer");
#endif
 native(wanted);stop(1);
#endif
}
