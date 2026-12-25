/* SPDX-License-Identifier: GPL-2.0-only */
/* Resident create+extend+truncate, actual journal metadata recovery. */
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
#include <unistd.h>
#define PATH "/mnt/sandbox/resize.txt"
static unsigned char expected[512],b[512];
static size_t size=0;
static void stop(int good){printf("RESIZE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void verify_fd(int fd){
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"resident size exact");
 ck(st.st_blocks==0,"resident resize owns zero separate blocks");
 ck(pread(fd,b,sizeof(b),0)==(ssize_t)size&&!memcmp(b,expected,size),"resident contents exact incl zero fill");
 ck(pread(fd,b,1,size)==0,"EOF exact");
}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(void){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");
 verify();ck(!umount("/mnt"),"native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
}
static void baseline(void){memset(expected,0,sizeof(expected));memcpy(expected,"base",4);size=4;}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(RESIZE_INIT)
 mountjournal("experimental_journal_init");
 int fd=open(PATH,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create empty file");size=0;verify_fd(fd);
 ck(write(fd,"hello",5)==5,"ordinary write extends empty resident file");
 memcpy(expected,"hello",5);size=5;verify_fd(fd);
 ck(pwrite(fd,"WORLD",5,10)==5,"past EOF write creates initialized zero gap");
 memcpy(expected+10,"WORLD",5);size=15;verify_fd(fd);
 ck(pwrite(fd,"!!",2,3)==2,"same-length resident overwrite");memcpy(expected+3,"!!",2);verify_fd(fd);
 ck(!ftruncate(fd,3),"truncate shrinks");memset(expected+3,0,sizeof(expected)-3);size=3;verify_fd(fd);
 ck(!ftruncate(fd,20),"truncate grows with zeros");size=20;verify_fd(fd);
 ck(ftruncate(fd,49153)<0,"oversize resident truncate refused");verify_fd(fd);
 ck(pwrite(fd,"Z",1,4096)<0,"oversize extending write refused");verify_fd(fd);
 close(fd);fd=open(PATH,O_RDWR|O_TRUNC);ck(fd>=0,"O_TRUNC to zero");
 memset(expected,0,sizeof(expected));size=0;verify_fd(fd);
 ck(write(fd,"base",4)==4,"ordinary write after O_TRUNC");baseline();verify_fd(fd);
 ck(!fsync(fd),"resident resize fsync");close(fd);verify();
 ck(!umount("/mnt"),"resize clean unmount");
 mountjournal("experimental_journal");verify();ck(!umount("/mnt"),"resize clean reopen");
 native();stop(1);
#elif defined(RESIZE_FAIL)
 baseline();mountjournal("experimental_journal");verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open resize transaction");
 ssize_t rc=pwrite(fd,"NEWDATA!",8,12);
 if(rc==8){memcpy(expected+12,"NEWDATA!",8);size=20;verify_fd(fd);close(fd);ck(!umount("/mnt"),"completed resize unmount");native();puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected extending-write transaction EIO");
 ck(fsync(fd)<0&&errno==EIO,"resize failure latch");
 ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further writes refused");
 ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"reads refused until recovery");cut();
#elif defined(RESIZE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected resize rollback failure refuses mount");cut();
#elif defined(RESIZE_RECOVER_OLD) || defined(RESIZE_RECOVER_NEW)
 baseline();
#ifdef RESIZE_RECOVER_NEW
 memcpy(expected+12,"NEWDATA!",8);size=20;
#endif
 mountjournal("experimental_journal");verify();ck(!umount("/mnt"),"resize recovery clean unmount");native();stop(1);
#else
#error test mode required
#endif
}
