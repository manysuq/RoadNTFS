/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#define BLOCK 4096U
#define FILE_SIZE (4200U*BLOCK)
static unsigned char buf[128*1024];
static void stop(int ok) { printf("LARGE_RUN_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected(size_t at,int sparse){if(sparse&&at/BLOCK<1600&&(at/BLOCK)%2)return 0;return (at*37+(at>>9)+13)%251;}
static void __attribute__((unused)) verify(const char*fs,const char*dev,int sparse){
 printf("CHECK %s %s sparse=%d\n",fs,dev,sparse);
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"mount readonly");
 int fd=open("/mnt/heavy.bin",O_RDONLY);check(fd>=0,"open mapped data");
 struct stat st;check(!fstat(fd,&st)&&st.st_size==FILE_SIZE,"logical size");
 for(size_t off=0;off<FILE_SIZE;){size_t n=FILE_SIZE-off;if(n>sizeof(buf))n=sizeof(buf);
  if(pread(fd,buf,n,off)!=(ssize_t)n)check(0,"sequential read");
  for(size_t i=0;i<n;i++)if(buf[i]!=expected(off+i,sparse)){fprintf(stderr,"mismatch at %zu: %u != %u\n",off+i,buf[i],expected(off+i,sparse));check(0,"sequential data");}
  off+=n;
 }
 check(1,"all 17,203,200 file bytes verified");
 for(unsigned j=0;j<113;j++){size_t off=((size_t)j*128367+4093)%(FILE_SIZE-8193);size_t n=8193;
  if(pread(fd,buf,n,off)!=(ssize_t)n)check(0,"random unaligned read");
  for(size_t i=0;i<n;i++)if(buf[i]!=expected(off+i,sparse))check(0,"random data");
 }
 check(1,"113 unaligned multi-run reads verified");
 unsigned char *p=mmap(NULL,FILE_SIZE,PROT_READ,MAP_PRIVATE,fd,0);check(p!=MAP_FAILED,"mmap");
 for(size_t i=0;i<FILE_SIZE;i++)if(p[i]!=expected(i,sparse))check(0,"mmap data");
 check(1,"mmap exact bytes");munmap(p,FILE_SIZE);
 check(pread(fd,buf,64,FILE_SIZE-7)==7,"EOF short read");close(fd);check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef LARGE_RUNS_RW
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"experimental RW mount");
 int fd=open("/mnt/heavy.bin",O_RDWR);check(fd>=0,"open large mapping on RW mount");
 check(pread(fd,buf,4096,0)==4096,"large mapping remains readable");memset(buf,0x33,4096);
 errno=0;check(pwrite(fd,buf,4096,0)<0&&errno==EOPNOTSUPP,"writer explicitly refuses >32 runs");close(fd);
 check(!umount("/mnt"),"unmount RW clone");
#else
 verify("rustntfs","/dev/vda",0);verify("rustntfs","/dev/vdb",0);verify("rustntfs","/dev/vdc",1);verify("rustntfs","/dev/vdd",0);
 const char *bad[]={"/dev/vde","/dev/vdf","/dev/vdg"};
 for(size_t i=0;i<sizeof(bad)/sizeof(bad[0]);i++){
  check(!mount(bad[i],"/mnt","rustntfs",MS_RDONLY,NULL),"bad large mapping mount");
  errno=0;int fd=open("/mnt/heavy.bin",O_RDONLY);check(fd<0,"bad mapping open refused");if(i==0)check(errno==EOPNOTSUPP,"over 4096 cap refused");
  struct stat st;check(lstat("/mnt/heavy.bin",&st)<0,"malformed inode not published");
  check(!umount("/mnt"),"unmount invalid");
 }
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 verify("ntfs3","/dev/vda",0);verify("ntfs3","/dev/vdb",0);verify("ntfs3","/dev/vdc",1);verify("ntfs3","/dev/vdd",0);verify("ntfs3","/dev/vde",0);
#endif
 stop(1);
}
