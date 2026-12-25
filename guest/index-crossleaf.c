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
#define ROOT "/mnt/wideindex/"
#define OWN ROOT "entry-015-new"
#define NEW ROOT "entry-079-new"
static void stop(int good){printf("INDEX_CROSSLEAF_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void checkfd(int fd,const char *want){char b[8];struct stat st;ck(!fstat(fd,&st)&&st.st_size==4&&pread(fd,b,sizeof(b),0)==4&&!memcmp(b,want,4),"exact inode data");}
static void __attribute__((unused)) verify(int moved){
 DIR *d=opendir(ROOT);ck(d!=NULL,"open indexed parent");unsigned seen[80]={0},count=0,own=0,new=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 if(!strcmp(e->d_name,"entry-015-new")){own++;continue;}
 if(!strcmp(e->d_name,"entry-079-new")){new++;continue;}
 unsigned n;int end=0;char expect[32];if(sscanf(e->d_name,"entry-%u%n",&n,&end)!=1||n>=80||e->d_name[end])stop(0);
 snprintf(expect,sizeof(expect),"entry-%03u",n);if(strcmp(expect,e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==80&&own==(unsigned)!moved&&new==(unsigned)moved,"exact 80 original files plus one renamed file");
 for(unsigned i=0;i<80;i++){char path[64];struct stat st;snprintf(path,sizeof(path),ROOT "entry-%03u",i);if(stat(path,&st)||st.st_size!=0||!S_ISREG(st.st_mode))stop(0);}
 int fd=open(moved?NEW:OWN,O_RDONLY);ck(fd>=0,"renamed file open");checkfd(fd,"base");close(fd);
 ck(access(moved?OWN:NEW,F_OK)<0&&errno==ENOENT,"other name absent");
}
static void __attribute__((unused)) native(int moved){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(moved);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IX_LAST_PREP) || defined(IX_FULL_PREP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 unsigned total=39;
 #ifdef IX_FULL_PREP
 total=57;
 #endif
 for(unsigned i=0;i<total;i++){char path[64];snprintf(path,sizeof(path),"/mnt/sandbox/item-%02u.txt",i);int fd=open(path,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&!close(fd),"fill synthetic leaves");}
 #ifdef IX_LAST_PREP
 for(unsigned i=1;i<18;i++){char path[64];snprintf(path,sizeof(path),"/mnt/sandbox/item-%02u.txt",i);ck(!unlink(path),"reduce source leaf to one key");}
 #endif
 ck(!umount("/mnt"),"clean boundary fixture");stop(1);
#elif defined(IX_LAST_REFUSE) || defined(IX_FULL_REFUSE)
 journal();
 #ifdef IX_LAST_REFUSE
 ck(rename("/mnt/sandbox/item-00.txt","/mnt/sandbox/item-99.txt")<0&&errno==EOPNOTSUPP,"last source leaf key refused");
 #else
 ck(rename("/mnt/sandbox/item-00.txt","/mnt/sandbox/item-99.txt")<0&&errno==ENOSPC,"full destination leaf refused");
 #endif
 ck(!access("/mnt/sandbox/item-00.txt",F_OK),"original source retained");ck(access("/mnt/sandbox/item-99.txt",F_OK)<0&&errno==ENOENT,"destination absent");ck(!umount("/mnt"),"clean boundary no-op");stop(1);
#elif defined(IX_SUCCESS)
 journal();verify(0);struct stat before,after;int fd=open(OWN,O_RDWR);ck(fd>=0&&!fstat(fd,&before),"open original");
 ck(!rename(OWN,NEW),"actual cross-leaf regular rename");ck(!stat(NEW,&after)&&after.st_ino==before.st_ino,"same inode");checkfd(fd,"base");verify(1);
 ck(pwrite(fd,"Z",1,0)==1,"write via original open fd in new leaf");checkfd(fd,"Zase");ck(pwrite(fd,"b",1,0)==1,"restore contents");verify(1);
 ck(rename(NEW,ROOT "entry-015")<0,"cross-leaf replacement refused");
 ck(rename(NEW,ROOT "NUL")<0,"reserved name refused");
 ck(!rename(NEW,OWN),"reverse cross-leaf rename");checkfd(fd,"base");verify(0);close(fd);
 ck(!rename(OWN,NEW),"final cross-leaf rename");verify(1);
 ck(!umount("/mnt"),"clean cross-leaf unmount");journal();verify(1);ck(!umount("/mnt"),"clean reopen");native(1);stop(1);
#elif defined(IX_FAIL)
 journal();verify(0);ck(rename(OWN,NEW)<0&&errno==EIO,"injected cross-leaf rename EIO");ck(open(ROOT "entry-000",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IX_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted cross-leaf recovery refused");cut();
#elif defined(IX_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"forged cross-leaf recovery refused");stop(1);
#elif defined(IX_OLD) || defined(IX_NEW)
 int moved=0;
 #ifdef IX_NEW
 moved=1;
 #endif
 journal();verify(moved);ck(!umount("/mnt"),"recovered clean");native(moved);stop(1);
#elif defined(IX_REFUSE)
 journal();verify(0);ck(rename(OWN,NEW)<0,"unsafe cross-leaf rename refused");verify(0);ck(!umount("/mnt"),"clean no-op");stop(1);
#else
#error variant required
#endif
}
