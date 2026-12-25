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
#define SRC DIR "src/victim.txt"
#define DST DIR "long-moved-victim.txt"
static void stop(int good){printf("MOVEEDIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"name absent");}
static ino_t verify(const char *p,const char *value){char b[128];struct stat st;int fd=open(p,O_RDONLY);ck(fd>=0,"open verification file");ck(!fstat(fd,&st)&&st.st_size==(off_t)strlen(value),"size exact");ck(read(fd,b,sizeof(b))==(ssize_t)strlen(value)&&!memcmp(b,value,strlen(value)),"data exact");close(fd);return st.st_ino;}
static void verify_native_data(const char *p){int fd=open(p,O_RDONLY);unsigned char b[8192];ck(fd>=0&&read(fd,b,sizeof(b))==sizeof(b),"open/read plain nonresident payload");for(unsigned i=0;i<sizeof(b);i++)if(b[i]!=(i*37)%251)stop(0);ck(read(fd,b,1)==0,"nonresident payload exact and EOF");close(fd);}
static void state(int s){verify(DIR "renamed-folder/ok.txt","ok");verify_native_data(DIR "native-renamed.bin");if(s){absent(SRC);verify(DST,"keepme");}else{verify(SRC,"keepme");absent(DST);}}
static void __attribute__((unused)) native(int s){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");state(s);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(MOVE_INIT) || defined(MOVE_INIT_KEEP)
 mountjournal("experimental_journal_init");
 ck(!rename(DIR "native.bin",DIR "native-renamed.bin"),"same-parent plain nonresident rename");verify_native_data(DIR "native-renamed.bin");
 ck(!mkdir(DIR "src",0755),"mkdir source parent");
 ck(!mkdir(DIR "src/into",0755),"mkdir distinct destination parent");
 ck(!rename(DIR "native-renamed.bin",DIR "src/into/n.bin"),"cross-parent plain nonresident move");
 verify_native_data(DIR "src/into/n.bin");
 ck(!rename(DIR "src/into/n.bin",DIR "native-renamed.bin"),"cross-parent nonresident move back");
 verify_native_data(DIR "native-renamed.bin");
 #ifndef MOVE_INIT_KEEP
 ck(!rmdir(DIR "src/into"),"remove temporary destination");
 #endif
 int fd=open(SRC,O_CREAT|O_RDWR,0644);ck(fd>=0&&write(fd,"keepme",6)==6,"create resident move source");
 struct stat st;ck(!fstat(fd,&st),"source inode");ino_t num=st.st_ino;
 ck(!rename(SRC,DST),"actual cross-parent move with open file descriptor");absent(SRC);ck(verify(DST,"keepme")==num,"same inode across parents");
 char b[8];ck(pread(fd,b,6,0)==6&&!memcmp(b,"keepme",6),"open source handle remains valid");
 ck(!rename(DST,SRC),"cross-parent move back");absent(DST);ck(verify(SRC,"keepme")==num,"same inode after move back");close(fd);
 ck(rename(SRC,DIR "native-renamed.bin")<0,"cross-parent replacement refused");
 ck(!mkdir(DIR "folder",0755),"mkdir rename folder");fd=open(DIR "folder/ok.txt",O_CREAT|O_RDWR,0644);ck(fd>=0&&write(fd,"ok",2)==2,"nested file");close(fd);
 ck(!rename(DIR "folder",DIR "renamed-folder"),"same-parent nonempty directory rename");absent(DIR "folder");verify(DIR "renamed-folder/ok.txt","ok");
 ck(rename(DIR "renamed-folder",DIR "src/folder")<0,"cross-parent directory move deliberately refused");
 state(0);ck(!umount("/mnt"),"clean cross-parent unmount");mountjournal("experimental_journal");state(0);ck(!umount("/mnt"),"clean reopen");native(0);stop(1);
#elif defined(MOVE_FAIL)
 mountjournal("experimental_journal");state(0);int rc=rename(SRC,DST);
 if(!rc){state(1);ck(!umount("/mnt"),"completed move unmount");native(1);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected move EIO");ck(open(DIR "native-renamed.bin",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(MOVE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted move recovery refuses mount");cut();
#elif defined(MOVE_RECOVER_OLD) || defined(MOVE_RECOVER_NEW)
 int s=0;
 #ifdef MOVE_RECOVER_NEW
 s=1;
 #endif
 mountjournal("experimental_journal");state(s);ck(!umount("/mnt"),"clean recovered unmount");native(s);stop(1);
#else
#error test mode required
#endif
}
