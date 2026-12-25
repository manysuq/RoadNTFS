/* SPDX-License-Identifier: GPL-2.0-only */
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
#define FILEPATH "/mnt/wideindex/entry-015-new"
static void stop(int good){printf("INDEX_RESIZE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void checkfd(int fd,const char *expected,size_t n){char b[512];struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)n,"exact inode size");ck(pread(fd,b,sizeof(b),0)==(ssize_t)n&&!memcmp(b,expected,n),"exact bytes including zero gap");ck(pread(fd,b,1,n)==0,"EOF exact");}
static void verify(const char *expected,size_t n){int fd=open(FILEPATH,O_RDONLY);ck(fd>=0,"open allocated-leaf file");checkfd(fd,expected,n);close(fd);for(unsigned i=0;i<80;i++){char path[64];struct stat st;snprintf(path,sizeof(path),"/mnt/wideindex/entry-%03u",i);if(stat(path,&st)||st.st_size!=0)stop(0);}puts("PASS: all original 80 inode sizes unchanged");}
static void __attribute__((unused)) native(const char *expected,size_t n){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(expected,n);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IR_INIT)
 journal();verify("",0);int fd=open(FILEPATH,O_RDWR);ck(fd>=0,"open empty file read/write");
 ck(write(fd,"abc",3)==3,"extend actual indexed resident file");checkfd(fd,"abc",3);
 ck(pwrite(fd,"XYZ",3,9)==3,"pwrite extending zero gap");checkfd(fd,"abc\0\0\0\0\0\0XYZ",12);
 ck(!ftruncate(fd,5),"truncate shrink");checkfd(fd,"abc\0\0",5);
 ck(!ftruncate(fd,8),"truncate grow zeros");checkfd(fd,"abc\0\0\0\0\0",8);
 ck(ftruncate(fd,513)<0,"oversize bounded resident truncate refused");checkfd(fd,"abc\0\0\0\0\0",8);close(fd);
 fd=open(FILEPATH,O_RDWR|O_TRUNC);ck(fd>=0,"O_TRUNC actual indexed file");checkfd(fd,"",0);
 ck(write(fd,"base",4)==4&&!fsync(fd),"write baseline and fsync");checkfd(fd,"base",4);close(fd);
 ck(!umount("/mnt"),"clean resize unmount");journal();verify("base",4);ck(!umount("/mnt"),"clean reopen");native("base",4);stop(1);
#elif defined(IR_FAIL)
 journal();verify("base",4);int fd=open(FILEPATH,O_RDWR|O_DSYNC);ck(fd>=0,"open resize fault target");
 ck(pwrite(fd,"NEWDATA!",8,12)<0&&errno==EIO,"injected index-resize transaction EIO");
 ck(fsync(fd)<0&&errno==EIO,"failed transaction latch");char b[8];ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"failed read refused");cut();
#elif defined(IR_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted resize recovery refused");cut();
#elif defined(IR_OLD) || defined(IR_NEW)
 const char *bytes="base";size_t n=4;
 #ifdef IR_NEW
 bytes="base\0\0\0\0\0\0\0\0NEWDATA!";n=20;
 #endif
 journal();verify(bytes,n);ck(!umount("/mnt"),"recovered clean");native(bytes,n);stop(1);
#elif defined(IR_REFUSE)

 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){
   ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at stronger mount preflight");stop(1);
 }
 verify("base",4);int fd=open(FILEPATH,O_RDWR);ck(fd>=0,"open mismatched duplicate key file");
 ck(ftruncate(fd,12)<0,"mismatched old I30 key refused");checkfd(fd,"base",4);close(fd);ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#else
#error variant required
#endif
}
