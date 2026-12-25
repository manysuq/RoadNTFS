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
#define DIR "/mnt/sandbox/"
#define VICTIM DIR "victim-dir"
#define NEW DIR "new-dir"
static void stop(int good){printf("DIREDIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"directory absent");}
static ino_t __attribute__((unused)) verify_dir(const char *p){struct stat st;ck(!stat(p,&st)&&S_ISDIR(st.st_mode),"directory stat");int fd=open(p,O_RDONLY|O_DIRECTORY);ck(fd>=0,"open directory");char b[256];ck(syscall(SYS_getdents64,fd,b,sizeof(b))>0,"read actual directory entries");close(fd);return st.st_ino;}
static void __attribute__((unused)) verify_file(const char *p){int fd=open(p,O_RDONLY);char b[8];ck(fd>=0,"open nested sentinel");ck(read(fd,b,sizeof(b))==2&&!memcmp(b,"ok",2),"nested sentinel bytes");close(fd);}
static void __attribute__((unused)) state(int s){verify_dir(DIR "kept-dir");verify_file(DIR "kept-dir/ok.txt");if(s==2)absent(VICTIM);else verify_dir(VICTIM);if(s==1)verify_dir(NEW);else absent(NEW);}
static void __attribute__((unused)) native(int s){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");state(s);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(DIR_INIT)
 mountjournal("experimental_journal_init");
 ck(!mkdir(DIR "branch",0755),"mkdir branch");ino_t retired=verify_dir(DIR "branch");
 ck(!mkdir(DIR "branch/leaf",0755),"nested mkdir");verify_dir(DIR "branch/leaf");
 int fd=open(DIR "branch/leaf/ok.txt",O_CREAT|O_RDWR,0644);ck(fd>=0,"create nested file");ck(write(fd,"ok",2)==2,"write nested file");close(fd);verify_file(DIR "branch/leaf/ok.txt");
 ck(rmdir(DIR "branch")<0&&errno==ENOTEMPTY,"nonempty parent rmdir refused");
 ck(rmdir(DIR "branch/leaf")<0&&errno==ENOTEMPTY,"nonempty child rmdir refused");
 ck(!unlink(DIR "branch/leaf/ok.txt"),"unlink nested resident file");
 fd=open(DIR "branch/leaf",O_RDONLY|O_DIRECTORY);ck(fd>=0,"open child directory");
 ck(rmdir(DIR "branch/leaf")<0&&errno==EBUSY,"open directory removal refused");close(fd);
 ck(!rmdir(DIR "branch/leaf"),"rmdir empty child");absent(DIR "branch/leaf");
 ck(!rmdir(DIR "branch"),"rmdir empty parent");absent(DIR "branch");
 ck(!mkdir(DIR "kept-dir",0755),"mkdir retained directory");ck(verify_dir(DIR "kept-dir")!=retired,"retired directory inode not reused");
 fd=open(DIR "kept-dir/ok.txt",O_CREAT|O_RDWR,0644);ck(fd>=0&&write(fd,"ok",2)==2,"nested retained file");close(fd);
 ck(!mkdir(VICTIM,0755),"mkdir victim directory");state(0);
 ck(mkdir(VICTIM,0755)<0&&errno==EEXIST,"duplicate mkdir refused");ck(mkdir(DIR "NUL",0755)<0,"reserved mkdir refused");
 ck(!umount("/mnt"),"clean directory edits unmount");mountjournal("experimental_journal");state(0);ck(!umount("/mnt"),"clean reopen");native(0);stop(1);
#elif defined(DIR_MKDIR_FAIL) || defined(DIR_RMDIR_FAIL)
 mountjournal("experimental_journal");state(0);
 #ifdef DIR_MKDIR_FAIL
 int rc=mkdir(NEW,0755),new_state=1;
 #else
 int rc=rmdir(VICTIM),new_state=2;
 #endif
 if(!rc){state(new_state);ck(!umount("/mnt"),"completed directory unmount");native(new_state);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected directory metadata EIO");
 ck(open(DIR "kept-dir/ok.txt",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(DIR_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted directory recovery refuses mount");cut();
#elif defined(DIR_RECOVER_OLD) || defined(DIR_MKDIR_NEW) || defined(DIR_RMDIR_NEW)
 int s=0;
 #ifdef DIR_MKDIR_NEW
 s=1;
 #elif defined(DIR_RMDIR_NEW)
 s=2;
 #endif
 mountjournal("experimental_journal");state(s);ck(!umount("/mnt"),"clean recovered unmount");native(s);stop(1);
#else
#error test mode required
#endif
}
