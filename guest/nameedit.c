/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <linux/fs.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define DIR "/mnt/sandbox/"
#define OLD DIR "victim.txt"
#define NEW DIR "long-renamed-victim.txt"
static void stop(int good){printf("NAMEEDIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"name absent");}
static ino_t __attribute__((unused)) verify(const char *p,const char *value){char b[128];struct stat st;int fd=open(p,O_RDONLY);ck(fd>=0,"open verification file");ck(!fstat(fd,&st)&&st.st_size==(off_t)strlen(value),"size exact");ck(read(fd,b,sizeof(b))==(ssize_t)strlen(value)&&!memcmp(b,value,strlen(value)),"data exact");close(fd);return st.st_ino;}
static int __attribute__((unused)) create(const char *p,const char *value){int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create fixture");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write fixture");return fd;}
static void __attribute__((unused)) verify_state(int state){verify(DIR "sentinel.txt","untouched");if(state==0){verify(OLD,"keepme");absent(NEW);}else if(state==1){absent(OLD);verify(NEW,"keepme");}else{absent(OLD);absent(NEW);}}
static void __attribute__((unused)) native(int state){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify_state(state);ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(EDIT_INIT)
 mountjournal("experimental_journal_init");
 int fd=create(DIR "alpha.txt","temporary");struct stat st;ck(!fstat(fd,&st),"old inode");
 ino_t old=st.st_ino;
 close(create(DIR "sentinel.txt","untouched"));
 ck(!rename(DIR "alpha.txt",DIR "zz-longer-name.txt"),"rename with open fd");
 absent(DIR "alpha.txt");ck(verify(DIR "zz-longer-name.txt","temporary")==old,"renamed inode preserved");
 ck(syscall(SYS_renameat2,AT_FDCWD,DIR "zz-longer-name.txt",AT_FDCWD,DIR "sentinel.txt",RENAME_NOREPLACE)<0&&errno==EEXIST,"explicit NOREPLACE refused");
 ck(rename(DIR "zz-longer-name.txt","/mnt/moved.txt")<0,"root directory move refused");
 ck(rename(DIR "zz-longer-name.txt",DIR "CON")<0,"reserved name refused");
 ck(unlink(DIR "zz-longer-name.txt")<0&&errno==EBUSY,"open unlink refused");
 char b[16];ck(pread(fd,b,9,0)==9&&!memcmp(b,"temporary",9),"open inode still readable");close(fd);
 ck(!rename(DIR "zz-longer-name.txt",DIR "a.txt"),"shorter rename");
 ck(!unlink(DIR "a.txt"),"closed unlink");absent(DIR "a.txt");
 fd=create(OLD,"keepme");ck(!fstat(fd,&st)&&st.st_ino!=old,"retired MFT record not reused in same mount");close(fd);
 verify_state(0);ck(!umount("/mnt"),"clean namespace unmount");mountjournal("experimental_journal");verify_state(0);ck(!umount("/mnt"),"clean reopen");native(0);stop(1);
#elif defined(EDIT_RENAME_FAIL) || defined(EDIT_UNLINK_FAIL)
 mountjournal("experimental_journal");verify_state(0);
 #ifdef EDIT_RENAME_FAIL
 int rc=rename(OLD,NEW),new_state=1;
 #else
 int rc=unlink(OLD),new_state=2;
 #endif
 if(!rc){verify_state(new_state);ck(!umount("/mnt"),"completed namespace unmount");native(new_state);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected namespace transaction EIO");
 ck(open(DIR "sentinel.txt",O_RDONLY)<0&&errno==EIO,"further opens refused after failure");cut();
#elif defined(EDIT_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted namespace recovery refuses mount");cut();
#elif defined(EDIT_RECOVER_OLD) || defined(EDIT_RENAME_NEW) || defined(EDIT_UNLINK_NEW)
 int state=0;
 #ifdef EDIT_RENAME_NEW
 state=1;
 #elif defined(EDIT_UNLINK_NEW)
 state=2;
 #endif
 mountjournal("experimental_journal");verify_state(state);ck(!umount("/mnt"),"recovered namespace clean unmount");native(state);stop(1);
#else
#error test mode required
#endif
}
