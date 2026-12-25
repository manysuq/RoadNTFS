/* SPDX-License-Identifier: GPL-2.0-only */
/* Real read-ahead lifetime/fault tests, only executable as disposable PID 1. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#define MIB (1024UL*1024)
static void stop(int good){printf("READSTRESS_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char *label){if(!ok){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(void){int fd=open("/rust_ntfs.ko",O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load module");close(fd);}
static void mount_ro(void){check(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"mount read-only");}
static void unmount_unload(void){check(!umount("/mnt"),"unmount and drain read-ahead");check(!syscall(SYS_delete_module,"rust_ntfs",0),"module unload");}
static int __attribute__((unused)) exact(const unsigned char *buf,size_t count,uint64_t pos){
 for(size_t i=0;i<count;i++){uint64_t off=pos+i;unsigned expected=((off/65536)*11+(off%65536)*37)%251;if(buf[i]!=expected)return 0;}return 1;
}
#if !defined(RNTFS_READ_FAULT) && !defined(RNTFS_MFT_FAULT)
struct linux_dirent64 {uint64_t ino;int64_t off;unsigned short reclen;unsigned char type;char name[];};
static void check_cookies(void){
 int fd=open("/mnt/wide",O_RDONLY|O_DIRECTORY);check(fd>=0,"open small-getdents directory");
 unsigned char b[96];int number=-2;off_t saved=-1;
 for(;;){
  int n=syscall(SYS_getdents64,fd,b,sizeof(b));check(n>=0,"small getdents batch");if(!n)break;
  for(int p=0;p<n;){
   struct linux_dirent64 *d=(void *)(b+p);if(d->reclen<20||p+d->reclen>n)stop(0);
   char expected[64];if(number==-2)strcpy(expected,".");else if(number==-1)strcpy(expected,"..");else snprintf(expected,sizeof(expected),"entry-%03d-long-name.txt",number);
   if(strcmp(d->name,expected)){fprintf(stderr,"directory entry %d: wanted %s, got %s\n",number,expected,d->name);stop(0);}
   if(number==49)saved=d->off;
   number++;p+=d->reclen;
  }
 }
 check(number==180&&saved>=2,"all 180 cached names and cookies exact");
 check(lseek(fd,saved,SEEK_SET)==saved,"seek to saved readdir cookie");
 int n=syscall(SYS_getdents64,fd,b,sizeof(b));
 struct linux_dirent64 *next=(void *)b;
 check(n>0&&!strcmp(next->name,"entry-050-long-name.txt"),"resume at exact next entry");close(fd);
}
struct worker {unsigned id;int ok;};
static void *read_worker(void *arg){
 struct worker *w=arg;unsigned char buf[4096];uint32_t rand=0x5ca1ab1eU+w->id*101U;
 int fd=open("/mnt/BENCH.BIN",O_RDONLY);if(fd<0)return NULL;
 for(unsigned i=0;i<64;i++){
  rand=rand*1664525U+1013904223U;off_t p=(off_t)(rand%16384)*4096;
  if(pread(fd,buf,sizeof(buf),p)!=sizeof(buf)||!exact(buf,sizeof(buf),p)){close(fd);return NULL;}
  char path[128],want[64];unsigned entry=(i*17+w->id)%180;
  snprintf(path,sizeof(path),"/mnt/WIDE/ENTRY-%03u-LONG-NAME.TXT",entry);
  int other=open(path,O_RDONLY);if(other<0){close(fd);return NULL;}
  int wanted=snprintf(want,sizeof(want),"Indexed directory record %03u\n",entry);
  if(read(other,buf,sizeof(buf))!=wanted||memcmp(buf,want,wanted)){close(other);close(fd);return NULL;}
  close(other);
 }
 // Ask the page cache to start speculative I/O, then abandon the file.
 // mount teardown below must wait for every locked folio and completion.
 posix_fadvise(fd,16*MIB,24*MIB,POSIX_FADV_WILLNEED);close(fd);w->ok=1;return NULL;
}
#ifdef RNTFS_EXPECT_LARGE
static void prove_large_folio(void){
 int fd=open("/mnt/bench.bin",O_RDONLY);check(fd>=0,"large folio file");
 unsigned char buf[64*1024];
 for(unsigned i=0;i<64;i++)
  check(read(fd,buf,sizeof(buf))==sizeof(buf)&&exact(buf,sizeof(buf),i*sizeof(buf)),"sequential large folio content");
 unsigned char *map=mmap(NULL,4*MIB,PROT_READ,MAP_PRIVATE,fd,0);
 check(map!=MAP_FAILED,"map sequentially populated data");
 int pm=open("/proc/self/pagemap",O_RDONLY), kf=open("/proc/kpageflags",O_RDONLY);
 check(pm>=0&&kf>=0,"guest pagemap and kpageflags available");
 unsigned compound=0;
 for(unsigned i=0;i<4*MIB/4096;i++){
  volatile unsigned char value=map[i*4096];
  if(!exact((const unsigned char*)&value,1,i*4096))stop(0);
  uint64_t pme=0,flags=0;
  off_t at=((uintptr_t)(map+i*4096)/4096)*8;
  if(pread(pm,&pme,sizeof(pme),at)!=sizeof(pme)||!(pme>>63))stop(0);
  uint64_t pfn=pme&((1ULL<<55)-1);
  if(!pfn||pread(kf,&flags,sizeof(flags),(off_t)pfn*8)!=sizeof(flags))stop(0);
  // UAPI KPF_COMPOUND_HEAD/TAIL (bits 15,16).
  if(flags&((1ULL<<15)|(1ULL<<16)))compound++;
 }
 printf("LARGE_FOLIO_COMPOUND_PAGES=%u/1024\n",compound);
 check(compound>0,"actual file page-cache compound folios observed");
 close(pm);close(kf);munmap(map,4*MIB);close(fd);
}
#endif
static void stress(void){
 for(unsigned cycle=0;cycle<6;cycle++){
  module();mount_ro();
  if(!cycle){
   check_cookies();
#ifdef RNTFS_EXPECT_LARGE
   prove_large_folio();
#endif
  }
  struct worker workers[4];pthread_t threads[4];
  for(unsigned i=0;i<4;i++){workers[i]=(struct worker){.id=cycle*4+i};check(!pthread_create(&threads[i],NULL,read_worker,&workers[i]),"spawn reader");}
  for(unsigned i=0;i<4;i++){check(!pthread_join(threads[i],NULL)&&workers[i].ok,"reader complete exact data and metadata");}
  int fd=open("/mnt/bench.bin",O_RDONLY);check(fd>=0,"mmap fd");
  unsigned char *map=mmap(NULL,65536,PROT_READ,MAP_PRIVATE,fd,922*4096);
  check(map!=MAP_FAILED&&exact(map,65536,922*4096),"mmap fault data exact");
  munmap(map,65536);posix_fadvise(fd,0,64*MIB,POSIX_FADV_WILLNEED);close(fd);
  unmount_unload();
 }
 puts("STRESS_COUNTS=6_mounts_24_readers_1536_random_reads_and_metadata");
}
#else
static void fault(void){
 module();mount_ro();
#if defined(RNTFS_MFT_FAULT)
 int fd=open("/mnt/bench.bin",O_RDONLY);
 check(fd<0&&errno==EIO,"persistent MFT buffer fault rejects lookup");
 fd=open("/mnt/bench.bin",O_RDONLY);
 check(fd<0&&errno==EIO,"repeated MFT fault not cached as valid inode");
 fd=open("/mnt/docs/子目录/данные.txt",O_RDONLY);
 check(fd>=0,"unaffected directory lookup after MFT fault");close(fd);
#else
 int fd=open("/mnt/bench.bin",O_RDONLY);check(fd>=0,"open file with read fault");
 unsigned char b[4096];memset(b,0xa5,sizeof(b));ssize_t n=pread(fd,b,sizeof(b),0);
#ifdef RNTFS_FAULT_ONCE
 check((n==(ssize_t)sizeof(b)&&exact(b,sizeof(b),0))||(n<0&&errno==EIO),"one-shot readahead error or verified demand retry");
 check(pread(fd,b,sizeof(b),0)==sizeof(b)&&exact(b,sizeof(b),0),"failed speculative folio retried exactly");
#else
 check(n<0&&errno==EIO,"persistent read fault reaches syscall");
 check(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"failed folio never uptodate");
 pid_t pid=fork();check(pid>=0,"fork mmap fault");
 if(!pid){
  void *map=mmap(NULL,4096,PROT_READ,MAP_PRIVATE,fd,0);if(map==MAP_FAILED)_exit(91);
  volatile unsigned char value=*((volatile unsigned char *)map);(void)value;_exit(92);
 }
 int status=0;check(waitpid(pid,&status,0)==pid&&WIFSIGNALED(status)&&WTERMSIG(status)==SIGBUS,"failed mmap page signals SIGBUS");
#endif
 check(pread(fd,b,sizeof(b),8*MIB)==sizeof(b)&&exact(b,sizeof(b),8*MIB),"unaffected data readable exactly");
 posix_fadvise(fd,12*MIB,24*MIB,POSIX_FADV_WILLNEED);close(fd);
#endif
 unmount_unload();
}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
#ifdef RNTFS_EXPECT_LARGE
 mkdir("/proc",0755);check(!mount("proc","/proc","proc",0,NULL),"guest proc");
#endif
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(RNTFS_READ_FAULT) || defined(RNTFS_MFT_FAULT)
 fault();
#else
 stress();
#endif
 stop(1);
}
