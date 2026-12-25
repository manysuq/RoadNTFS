/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define SRC "/mnt/sandbox/source.tmp"
#define DST "/mnt/sandbox/final.txt"
static void stop(int good){printf("REPLACE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void journal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void __attribute__((unused)) cut(void){for(;;){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static ino_t statfd(int fd,const char *value){
 char b[64];struct stat st;size_t n=strlen(value);
 ck(!fstat(fd,&st)&&st.st_nlink==1&&st.st_size==(off_t)n&&st.st_blocks==0,"exact resident size/link/block count");
 ck(pread(fd,b,sizeof(b),0)==(ssize_t)n&&!memcmp(b,value,n),"exact resident bytes");return st.st_ino;
}
static ino_t ino(const char *path,const char *value){int fd=open(path,O_RDONLY);ck(fd>=0,"open by name");ino_t n=statfd(fd,value);close(fd);return n;}
static ino_t __attribute__((unused)) create(const char *path,const char *value){
 int fd=open(path,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&write(fd,value,strlen(value))==(ssize_t)strlen(value)&&!fsync(fd),"create durable resident fixture");
 ino_t n=statfd(fd,value);close(fd);return n;
}
static ino_t verify(int replaced){
 if(replaced){ck(access(SRC,F_OK)<0&&errno==ENOENT,"source name removed");return ino(DST,"source-data");}
 else{ino(DST,"victim-old");return ino(SRC,"source-data");}
}
static void __attribute__((unused)) native(int replaced){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native RO remount");verify(replaced);ck(!umount("/mnt"),"native unmount");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(REPLACE_INIT)
 journal("experimental_journal_init");ino_t src=create(SRC,"source-data");
 for(unsigned i=0;i<4;i++){char path[96];snprintf(path,sizeof(path),"/mnt/linkdst/pad-%u",i);create(path,"pad");}
 ino_t victim=create(DST,"victim-old");ck(src/4!=victim/4,"target FILE record block distinct");
 verify(0);ck(!umount("/mnt"),"clean init unmount");native(0);stop(1);
#elif defined(REPLACE_SMOKE)
 journal("experimental_journal");ino_t src=verify(0);ino_t victim=ino(DST,"victim-old");
 int sfd=open(SRC,O_RDWR),vfd=open(DST,O_RDONLY);ck(sfd>=0&&vfd>=0,"source and victim open");
 ck(rename(SRC,DST)<0&&errno==EBUSY,"open last-link victim cannot be replaced");verify(0);
 ck(syscall(SYS_renameat2,AT_FDCWD,SRC,AT_FDCWD,DST,RENAME_NOREPLACE)<0&&errno==EEXIST,"NOREPLACE preserves both names");verify(0);
 close(vfd);ck(!rename(SRC,DST),"atomic same-parent replacement");
 ck(verify(1)==src&&statfd(sfd,"source-data")==src,"source inode and open handle retained");close(sfd);
 ck(create("/mnt/sandbox/new-after","new")!=victim,"victim FILE retired until remount");
 ck(!umount("/mnt"),"clean replacement unmount");journal("experimental_journal");ck(verify(1)==src,"same source inode after reopen");
 ck(!umount("/mnt"),"Rust reopen unmount");native(1);stop(1);
#elif defined(REPLACE_FAIL)
 journal("experimental_journal");ino_t src=verify(0);
 int rc=rename(SRC,DST);
 if(!rc){ck(verify(1)==src,"atomic replacement resulting inode");ck(!umount("/mnt"),"completed unmount");native(1);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(rc<0&&errno==EIO,"injected replace EIO");ck(open(SRC,O_RDONLY)<0&&errno==EIO,"pending transaction latch");cut();
#elif defined(REPLACE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted or invalid replacement recovery refused");cut();
#elif defined(REPLACE_OLD) || defined(REPLACE_NEW)
 int replaced=0;
#ifdef REPLACE_NEW
 replaced=1;
#endif
 journal("experimental_journal");verify(replaced);ck(!umount("/mnt"),"clean recovered unmount");native(replaced);stop(1);
#elif defined(REPLACE_REFUSE)
 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at mount");stop(1);}
 verify(0);ck(rename(SRC,DST)<0&&(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP),"unsafe replacement refused");verify(0);ck(!umount("/mnt"),"refused clean unmount");stop(1);
#else
#error test mode required
#endif
}
