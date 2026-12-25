/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <dirent.h>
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
#define DIRPATH "/mnt/wideindex/"
#define OWN DIRPATH "entry-015-new"
#define RENAMED DIRPATH "entry-015-renamed"
static void stop(int good){printf("INDEX_NAME_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void checkfd(int fd){char b[8];struct stat st;ck(!fstat(fd,&st)&&st.st_size==4&&pread(fd,b,sizeof(b),0)==4&&!memcmp(b,"base",4),"inode size/data exact");}
static void absent(const char *p){ck(access(p,F_OK)<0&&errno==ENOENT,"name absent");}
static void verify(int state){
 DIR *d=opendir(DIRPATH);ck(d!=NULL,"open wide directory");unsigned seen[80]={0},count=0,own=0,renamed=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
    if(!strcmp(e->d_name,"entry-015-new")){own++;continue;}if(!strcmp(e->d_name,"entry-015-renamed")){renamed++;continue;}
    unsigned n;int end=0;char expect[32];if(sscanf(e->d_name,"entry-%u%n",&n,&end)!=1||n>=80||e->d_name[end])stop(0);snprintf(expect,sizeof(expect),"entry-%03u",n);if(strcmp(expect,e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==80&&own==(unsigned)(state==0)&&renamed==(unsigned)(state==1),"exact membership including all original 80");
 for(unsigned i=0;i<80;i++){char path[64];struct stat st;snprintf(path,sizeof(path),DIRPATH "entry-%03u",i);if(stat(path,&st)||st.st_size!=0)stop(0);}puts("PASS: all pre-existing file sizes exact");
 if(state==2){absent(OWN);absent(RENAMED);}else{int fd=open(state==0?OWN:RENAMED,O_RDONLY);ck(fd>=0,"open retained file");checkfd(fd);close(fd);absent(state==0?RENAMED:OWN);}
}
static void __attribute__((unused)) native(int state){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(state);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IN_INIT)
 journal();verify(0);struct stat st,before;int fd=open(OWN,O_RDWR);ck(fd>=0&&!fstat(fd,&before),"open before rename");
 ck(!rename(OWN,RENAMED),"longer same-leaf rename with open fd");ck(!stat(RENAMED,&st)&&st.st_ino==before.st_ino,"same MFT inode");checkfd(fd);verify(1);
 ck(rename(RENAMED,DIRPATH "entry-079")<0,"cross-leaf replacement refused");ck(rename(RENAMED,DIRPATH "entry-018")<0,"replacement refused");ck(rename(RENAMED,DIRPATH "NUL")<0,"reserved rename refused");
 ck(unlink(RENAMED)<0&&errno==EBUSY,"open-unlink refused");checkfd(fd);close(fd);
 ck(!rename(RENAMED,OWN),"shorter same-leaf rename");verify(0);
 const char *temp=DIRPATH "entry-016-new",*next=DIRPATH "entry-017-new";
 fd=open(temp,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&write(fd,"base",4)==4&&!fstat(fd,&before),"create and write bounded erase fixture");close(fd);
 ck(!unlink(temp),"actual closed indexed unlink");absent(temp);
 fd=open(next,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&!fstat(fd,&st)&&st.st_ino!=before.st_ino,"retired MFT slot not reused this mount");close(fd);ck(!unlink(next),"unlink second file");absent(next);
 verify(0);ck(!umount("/mnt"),"clean edits unmount");journal();verify(0);ck(!umount("/mnt"),"clean reopen");native(0);stop(1);
#elif defined(IN_RENAME_FAIL) || defined(IN_UNLINK_FAIL)
 journal();verify(0);
 #ifdef IN_RENAME_FAIL
 ck(rename(OWN,RENAMED)<0&&errno==EIO,"injected same-leaf rename transaction EIO");
 #else
 ck(unlink(OWN)<0&&errno==EIO,"injected closed indexed unlink transaction EIO");
 #endif
 ck(open(DIRPATH "entry-000",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IN_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted name recovery refused");cut();
#elif defined(IN_OLD) || defined(IN_RENAME_NEW) || defined(IN_UNLINK_NEW)
 int state=0;
 #ifdef IN_RENAME_NEW
 state=1;
 #elif defined(IN_UNLINK_NEW)
 state=2;
 #endif
 journal();verify(state);ck(!umount("/mnt"),"recovered clean");native(state);stop(1);
#else
#error variant required
#endif
}
