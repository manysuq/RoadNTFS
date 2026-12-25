/* SPDX-License-Identifier: GPL-2.0-only */
/* Ordinary equal same-size fragmented pwrite benchmark and recovery guest. */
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
static void stop(int good){printf("FRAGMENT_WRITE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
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
/* Keep diagnostic ring-buffer lines off the timed stdout stream. The
 * original guest console loglevel already suppresses INFO. Drain exactly
 * after each timed call; diagnostics only, not a candidate runtime. */
static void __attribute__((unused)) proof_drain(int kfd,const char*phase){
 char line[4096];ssize_t n;printf("RNTFS_PROOF_WINDOW=%s\n",phase);
 while((n=read(kfd,line,sizeof(line)-1))>0){line[n]=0;char *p=strstr(line,"RNTFS_PROOF stage=");if(p)printf("%s",p);}
 ck(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK),"diagnostic guest ring drained");
}
static void __attribute__((unused)) timed(int fd,const char*phase,const unsigned char*payload){
 struct io_stats io0=iostats();unsigned long long start=now();int rc=pwrite(fd,payload,SIZE,0)==SIZE?0:-1;unsigned long long op=now();if(!rc)rc=fsync(fd);unsigned long long fs=now();if(!rc)rc=syncfs(fd);unsigned long long end=now();struct io_stats io1=iostats();
 ck(!rc,"successful full-size pwrite plus fsync/syncfs");ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush&&io1.read_ms>=io0.read_ms&&io1.write_ms>=io0.write_ms&&io1.flush_ms>=io0.flush_ms,"monotonic block stats");
 printf("%s_TOTAL_NS=%llu\n%s_PWRITE_NS=%llu\n%s_FSYNC_NS=%llu\n%s_SYNCFS_NS=%llu\n%s_READ_IOS=%llu\n%s_WRITE_IOS=%llu\n%s_WRITE_SECTORS=%llu\n%s_FLUSH_IOS=%llu\n%s_READ_IO_MS=%llu\n%s_WRITE_IO_MS=%llu\n%s_FLUSH_IO_MS=%llu\n",phase,end-start,phase,op-start,phase,fs-op,phase,end-fs,phase,io1.r-io0.r,phase,io1.w-io0.w,phase,io1.sectors-io0.sectors,phase,io1.flush-io0.flush,phase,io1.read_ms-io0.read_ms,phase,io1.write_ms-io0.write_ms,phase,io1.flush_ms-io0.flush_ms);
 verify_fd(fd,payload);
}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"disk statistics proc");ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");baseline();
#if defined(FRAG_INIT)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize explicit journal");verify_path(expected);ck(!umount("/mnt"),"clean initialization");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(FRAG_BENCH)
#ifdef FRAG_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW");
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"explicit journal mount " JOURNAL_OPTIONS);
#endif
 int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"benchmark durable ordinary FD");verify_fd(fd,expected);ck(!syncfs(fd),"warm data and prior sync");
 /* First write includes the implementation's normal ownership validation.
  * Second write is the same-sized actual request on the same
  * open FD, which is closed afterward; no bypass of its cache, lock or journal verification. */
 int kfd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kfd>=0,"open diagnostic guest ring");proof_drain(kfd,"MOUNT");
 timed(fd,"FIRST",first);proof_drain(kfd,"FIRST");
 timed(fd,"WARM",second);proof_drain(kfd,"WARM");close(kfd);close(fd);ck(!umount("/mnt"),"clean writer unmount");
#ifdef FRAG_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust writer");
#endif
 native(second);stop(1);
#elif defined(FRAG_OLD_READ_FAIL)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"grouped old-read mount");
 int fd=open(path,O_RDWR|O_DSYNC);struct stat st;ck(fd>=0&&!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"ordinary target without pre-read");
 /* No target read before pwrite: inject the actual old capture, not a
  * verification/read-ahead of the same physical sector. */
 ck(pwrite(fd,first,SIZE,0)<0&&errno==EIO,"actual old DATA read EIO");
 ck(pwrite(fd,first,1,0)<0&&errno==EIO,"write failure latched before journal");
 cut();
#elif defined(FRAG_READ_OPTIONS)
 module("/rust_ntfs.ko");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_batch_old_data")<0&&(errno==EINVAL||errno==EROFS),"old-data batch requires explicit journal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite,experimental_batch_old_data")<0&&(errno==EINVAL||errno==EROFS),"old-data batch not accepted unlogged");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,"experimental_journal,experimental_batch_old_data")<0&&(errno==EINVAL||errno==EROFS),"old-data batch not accepted RO");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_batch_old_data=1")<0&&errno==EINVAL,"valued old-data flag refused");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_batch_old_data"),"independent old-data group explicit mount accepted");verify_path(expected);
 ck(!umount("/mnt"),"old-data group clean unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(FRAG_PARTIAL)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"grouped ordinary partial mount");
 int fd=open(path,O_RDWR|O_SYNC);ck(fd>=0,"O_SYNC ordinary FD");verify_fd(fd,expected);
 const size_t offsets[]={17,B-23,19*B+101,SIZE-4097};
 const size_t lengths[]={41,2*B+41,9*B+19,4097};
 for(size_t i=0;i<sizeof(offsets)/sizeof(offsets[0]);i++){
  ck(pwrite(fd,first+offsets[i],lengths[i],offsets[i])==(ssize_t)lengths[i],"exact partial same-size write");
  memcpy(expected+offsets[i],first+offsets[i],lengths[i]);ck(!fsync(fd)&&!syncfs(fd),"partial durable fsync/syncfs");verify_fd(fd,expected);
 }
 ck(pwrite(fd,first,0,0)==0,"zero-byte write unchanged");
 verify_fd(fd,expected);close(fd);ck(!umount("/mnt"),"partial clean unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(FRAG_OPTIONS)
 module("/rust_ntfs.ko");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_batch_data")<0&&(errno==EINVAL||errno==EROFS),"batch-data requires explicit journal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite,experimental_batch_data")<0&&(errno==EINVAL||errno==EROFS),"unlogged writer cannot group data");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,"experimental_journal,experimental_batch_data")<0&&(errno==EINVAL||errno==EROFS),"RO cannot request data grouping");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_batch_data=1")<0&&errno==EINVAL,"flag value refused");
 /* A volume bearing the reserved private journal intentionally refuses
  * the older plain RO path: it cannot bypass pending recovery. */
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0&&errno==EOPNOTSUPP,"reserved journal still requires recovery path");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"normal explicit serial mount remains accepted");verify_path(expected);
 ck(!umount("/mnt"),"serial unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(FRAG_FAIL)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"explicit journal mount " JOURNAL_OPTIONS);int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"fault test ordinary FD");verify_fd(fd,expected);
 ck(pwrite(fd,first,SIZE,0)<0&&errno==EIO,"actual injected full-write EIO");ck(pwrite(fd,first,1,0)<0&&errno==EIO,"write failure latched");cut();
#elif defined(FRAG_RECOVER)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"serial journal recovery");verify_path(expected);ck(!umount("/mnt"),"clean recovery unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(expected);stop(1);
#elif defined(FRAG_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted rollback refuses mount");cut();
#elif defined(FRAG_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"dishonest pending picture refused");stop(1);
#else
#error explicit guest mode required
#endif
}
