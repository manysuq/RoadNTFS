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
#include <dirent.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
static void stop(int ok) { printf("HARDLINK_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static ino_t file(const char*fs,const char*dev,const char*path,unsigned links,const char*data){
 struct stat st;check(!lstat(path,&st)&&S_ISREG(st.st_mode),"regular hardlink stat");
 printf("LINK_STAT fs=%s dev=%s path=%s ino=%llu nlink=%lu blocks=%llu size=%lld\n",fs,dev,path,(unsigned long long)st.st_ino,(unsigned long)st.st_nlink,(unsigned long long)st.st_blocks,(long long)st.st_size);
 check(st.st_nlink==links,"actual non-DOS hardlink count");char got[128];int fd=open(path,O_RDONLY);check(fd>=0&&read(fd,got,sizeof(got))==(ssize_t)strlen(data)&&!memcmp(got,data,strlen(data)),"hardlink payload exact");close(fd);return st.st_ino;
}
static void verify(const char*fs,const char*dev,int mixed){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"hardlink RO mount");
 ino_t first=file(fs,dev,"/mnt/links/LongFilename.txt",3,"three hard links\n");
 check(file(fs,dev,"/mnt/other/second.txt",3,"three hard links\n")==first,"same inode across hardlink dirs");
 check(file(fs,dev,"/mnt/third/third.txt",3,"three hard links\n")==first,"same inode third hardlink");
 ino_t paired=file(fs,dev,"/mnt/links/OnlyLongName.txt",mixed?3:1,"single DOS-paired file\n");
 if(mixed){check(file(fs,dev,"/mnt/other/dos-second.txt",3,"single DOS-paired file\n")==paired,"same paired inode second");check(file(fs,dev,"/mnt/third/dos-third.txt",3,"single DOS-paired file\n")==paired,"same paired inode third");}
 file(fs,dev,"/mnt/links/PlainName.txt",1,"single plain file\n");file(fs,dev,"/mnt/links/SHORT.TXT",1,"combined Win32 DOS name\n");
 struct stat alias;errno=0;int rc=lstat("/mnt/links/ONLYLO~1.TXT",&alias);
 printf("DOS_LOOKUP fs=%s dev=%s rc=%d errno=%d\n",fs,dev,rc,errno);
 check(!rc&&alias.st_ino==paired&&alias.st_nlink==(unsigned)(mixed?3:1),"short alias same inode and literal link count");
 check(!lstat("/mnt/links/onlylo~1.txt",&alias)&&alias.st_ino==paired,"UpCase short alias casefold");
 DIR*d=opendir("/mnt/links");check(d!=NULL,"open links dir");unsigned count=0;struct dirent*e;
 while((e=readdir(d)))if(strcmp(e->d_name,".")&&strcmp(e->d_name,"..")){check(strcmp(e->d_name,"ONLYLO~1.TXT")!=0,"no duplicate DOS alias enumeration");count++;}
 closedir(d);check(count==4,"exact real directory names");check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
 verify("rustntfs","/dev/vda",0);verify("rustntfs","/dev/vdb",1);verify("rustntfs","/dev/vdc",1);
 for(char c='d';c<='g';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed link metadata mount");
  struct stat st;errno=0;const char *name=c=='d'?"/mnt/links/LongFilename.txt":"/mnt/links/OnlyLongName.txt";
  check(lstat(name,&st)<0&&errno==EIO,"invalid header/DOS/listed links refused");file("rustntfs",dev,"/mnt/links/PlainName.txt",1,"single plain file\n");check(!umount("/mnt"),"bad unmount");}
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 verify("ntfs3","/dev/vda",0);verify("ntfs3","/dev/vdb",1);verify("ntfs3","/dev/vdc",1);
 stop(1);
}
