/* SPDX-License-Identifier: GPL-2.0-only */
/* Resident MFT metadata transaction integration, disposable PID 1 only. */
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
#define PATH "/mnt/hello.txt"
static unsigned char expected[]="Hello from the Rust NTFS kernel driver!\n";
static unsigned char b[sizeof(expected)-1];
static void stop(int good){printf("RESIDENT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) verify(void){
 int fd=open(PATH,O_RDONLY);ck(fd>=0,"open resident verification file");
 ck(pread(fd,b,sizeof(b),0)==sizeof(b)&&!memcmp(b,expected,sizeof(b)),"entire resident payload exact");
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==sizeof(b),"resident size preserved");
 close(fd);
}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void __attribute__((unused)) native(void){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount after clean metadata");
 verify();ck(!umount("/mnt"),"native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(RESIDENT_INIT)
 mountjournal("experimental_journal_init");verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open resident data");
 ck(pwrite(fd,"TEST",4,6)==4,"resident same-length transaction committed");
 memcpy(expected+6,"TEST",4);
 ck(pread(fd,b,sizeof(b),0)==sizeof(b)&&!memcmp(b,expected,sizeof(b)),"same inode cached resident bytes updated");
 ck(!fsync(fd),"resident commit durable");close(fd);verify();
 ck(!umount("/mnt"),"unmount resident transaction");
 mountjournal("experimental_journal");verify();ck(!umount("/mnt"),"reopen resident journal clean");
 native();stop(1);
#elif defined(RESIDENT_FAIL)
 memcpy(expected+6,"TEST",4);mountjournal("experimental_journal");verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open resident transaction");
 ssize_t rc=pwrite(fd,"ABCDE",5,0);
 if(rc==5){memcpy(expected,"ABCDE",5);close(fd);verify();ck(!umount("/mnt"),"completed resident unmount");native();puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected metadata transaction failure returned EIO");
 ck(fsync(fd)<0&&errno==EIO,"metadata failure latch");
 ck(pwrite(fd,"Z",1,15)<0&&errno==EIO,"later resident writes refused");
 ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"reads refused until metadata recovery");
 cut();
#elif defined(RESIDENT_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected resident rollback fault refuses mount");
 cut();
#elif defined(RESIDENT_RECOVER_OLD) || defined(RESIDENT_RECOVER_NEW)
 memcpy(expected+6,"TEST",4);
#ifdef RESIDENT_RECOVER_NEW
 memcpy(expected,"ABCDE",5);
#endif
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0,"ordinary RO may not bypass journal recovery");
 mountjournal("experimental_journal");verify();
 ck(!umount("/mnt"),"recovered clean journal unmount");
 native();stop(1);
#else
#error test mode required
#endif
}
