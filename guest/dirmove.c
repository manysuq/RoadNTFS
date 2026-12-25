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
#define SRC "/mnt/sandbox/moving"
#define DST "/mnt/linkdst/inner/moved-folder"
#define ITEM "/child/item.txt"
static void stop(int good){printf("DIRMOVE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void __attribute__((unused)) data(int fd){char b[8];ck(pread(fd,b,7,0)==7&&!memcmp(b,"subtree",7),"nested source payload exact");}
static ino_t __attribute__((unused)) state(int moved){
 struct stat st;const char *name=moved?DST:SRC;const char *absent=moved?SRC:DST;
 ck(stat(absent,&st)<0&&errno==ENOENT,"other directory name absent");
 ck(!stat(name,&st)&&S_ISDIR(st.st_mode),"directory present");ino_t n=st.st_ino;
 char item[256];snprintf(item,sizeof(item),"%s%s",name,ITEM);
 int fd=open(item,O_RDONLY);ck(fd>=0,"nested child open");data(fd);close(fd);return n;
}
static void __attribute__((unused)) native(int moved){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");state(moved);ck(!umount("/mnt"),"native unmount");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(DIRMOVE_INIT)
 mountjournal("experimental_journal_init");state(0);ck(!umount("/mnt"),"clean init unmount");native(0);stop(1);
#elif defined(DIRMOVE_SMOKE)
 mountjournal("experimental_journal");ino_t before=state(0);
 int fd=open(SRC ITEM,O_RDONLY);ck(fd>=0,"existing nested file FD");int dir=open(SRC,O_DIRECTORY|O_RDONLY);ck(dir>=0,"existing directory FD");
 ck(rename(SRC,SRC "/child/cycle")<0,"descendant cycle refused");
 ck(rename(SRC,"/mnt/linkdst/inner")<0,"replacement refused");
 ck(!rename(SRC,DST),"cross-parent nonempty directory move");ck(state(1)==before,"same directory inode");data(fd);
 int child=openat(dir,"child/item.txt",O_RDONLY);ck(child>=0,"openat old directory handle");data(child);close(child);
 ck(!rename(DST,SRC),"reverse move through nested ancestry");ck(state(0)==before,"same inode restored");
 ck(!rename(SRC,"/mnt/sandbox/sibling/moved-folder"),"move into sibling with source parent as destination ancestor");
 struct stat st;ck(!stat("/mnt/sandbox/sibling/moved-folder",&st)&&st.st_ino==before,"same inode in sibling");
 data(fd);ck(!rename("/mnt/sandbox/sibling/moved-folder",SRC),"return through shared ancestor");
 ck(state(0)==before,"original directory restored through shared ancestry");
 ck(!rename(SRC,DST),"second forward move");ck(state(1)==before,"same inode on final move");data(fd);close(fd);close(dir);
 ck(!umount("/mnt"),"Rust clean unmount");mountjournal("experimental_journal");state(1);ck(!umount("/mnt"),"Rust reopen");native(1);stop(1);
#elif defined(DIRMOVE_FAIL)
 mountjournal("experimental_journal");ino_t before=state(0);
 int rc=rename(SRC,DST);
 if(!rc){ck(state(1)==before,"same inode");ck(!umount("/mnt"),"completed move unmount");native(1);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected directory move EIO");ck(open("/mnt/occupied.bin",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(DIRMOVE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted or invalid directory move recovery refused");cut();
#elif defined(DIRMOVE_RECOVER_OLD) || defined(DIRMOVE_RECOVER_NEW)
 int moved=0;
#ifdef DIRMOVE_RECOVER_NEW
 moved=1;
#endif
 mountjournal("experimental_journal");state(moved);ck(!umount("/mnt"),"recovery clean unmount");native(moved);stop(1);
#elif defined(DIRMOVE_REFUSE)
 mountjournal("experimental_journal");state(0);
 ck(rename(SRC,DST)<0&&(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP),"invalid ancestry refused before write");
 ck(!umount("/mnt"),"refused transaction clean unmount");stop(1);
#else
#error test mode required
#endif
}
