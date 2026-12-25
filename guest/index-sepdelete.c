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
#define ROOT "/mnt/sandbox/"
static void stop(int good){printf("INDEX_SEPDELETE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static unsigned total,target,pred;static int allocated;static char targetpath[64],predpath[64];
static void path(char *p,unsigned n){snprintf(p,64,allocated?ROOT "item-%03u.txt":ROOT "item-%02u.txt",n);}
static void setup(int a){allocated=a;total=a?90:39;target=a?17:18;pred=target-1;path(targetpath,target);path(predpath,pred);}
static void checkfd(int fd,const char *want,size_t n){char b[32];struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)n&&pread(fd,b,sizeof(b),0)==(ssize_t)n&&!memcmp(b,want,n),"exact resident data");}
static void verify(int removed,int singleton){
 DIR *d=opendir(ROOT);ck(d!=NULL,"open indexed parent");unsigned seen[100]={0},count=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 unsigned n;int end=0;char expect[64];if(sscanf(e->d_name,"item-%u.txt%n",&n,&end)!=1||!end||n>=total||e->d_name[end]||(removed&&n==target)||(singleton&&n<pred))stop(0);
 path(expect,n);if(strcmp(expect+strlen(ROOT),e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==total-(unsigned)removed-(singleton?pred:0),"exact original membership minus deleted keys");
 for(unsigned i=0;i<total;i++){char p[64];struct stat st;path(p,i);
    if((removed&&i==target)||(singleton&&i<pred)){if(access(p,F_OK)>=0||errno!=ENOENT)stop(0);continue;}
    if(stat(p,&st)||!S_ISREG(st.st_mode))stop(0);
    if(i==pred||i==target){int fd=open(p,O_RDONLY);ck(fd>=0,"open target/predecessor");checkfd(fd,i==pred?"pred":"base",4);close(fd);}
    else if(st.st_size!=0)stop(0);
 }
}
static void __attribute__((unused)) native(int removed,int singleton){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(removed,singleton);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(SD_ALLOC_BASE)||defined(SD_ALLOC_SUCCESS)||defined(SD_ALLOC_FAIL)||defined(SD_ALLOC_OLD)||defined(SD_ALLOC_NEW)||defined(SD_ALLOC_SINGLE_PREP)||defined(SD_ALLOC_SINGLE_REFUSE)||defined(SD_ALLOC_REFUSE)
 setup(1);
#else
 setup(0);
#endif
#if defined(SD_ROOT_BASE)||defined(SD_ALLOC_BASE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 for(unsigned i=0;i<total;i++){char p[64];path(p,i);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create separator deletion fixture");if(i==target||i==pred)ck(write(fd,i==target?"base":"pred",4)==4,"resident data before split/promotion");close(fd);}
 verify(0,0);ck(!umount("/mnt"),"clean separator deletion baseline");stop(1);
#elif defined(SD_ROOT_SUCCESS)||defined(SD_ALLOC_SUCCESS)
 journal();verify(0,0);struct stat victim,previous,after;
 int fd=open(targetpath,O_RDONLY);ck(fd>=0&&!fstat(fd,&victim),"open target inode");ck(unlink(targetpath)<0&&errno==EBUSY,"open victim deletion refused");close(fd);
 fd=open(predpath,O_RDWR);ck(fd>=0&&!fstat(fd,&previous),"open predecessor inode");
 ck(!unlink(targetpath),"actual internal separator deletion");verify(1,0);ck(!stat(predpath,&after)&&after.st_ino==previous.st_ino,"predecessor kept same inode");checkfd(fd,"pred",4);
 ck(pwrite(fd,"P",1,0)==1,"write through same predecessor fd after separator move");checkfd(fd,"Pred",4);ck(pwrite(fd,"p",1,0)==1,"restore predecessor data");close(fd);
 int newfd=open(targetpath,O_CREAT|O_EXCL|O_RDWR,0644);ck(newfd>=0&&!fstat(newfd,&after)&&after.st_ino!=victim.st_ino,"retired target inode not reused");close(newfd);
 ck(!unlink(targetpath),"remove newly created ordinary leaf file");verify(1,0);
 ck(!umount("/mnt"),"clean deletion");journal();verify(1,0);ck(!umount("/mnt"),"clean reopen");native(1,0);stop(1);
#elif defined(SD_ROOT_FAIL)||defined(SD_ALLOC_FAIL)
 journal();verify(0,0);ck(unlink(targetpath)<0&&errno==EIO,"injected separator unlink EIO");
 char p[64];path(p,0);ck(open(p,O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(SD_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted separator deletion recovery refused");cut();
#elif defined(SD_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"forged separator deletion recovery refused");stop(1);
#elif defined(SD_ROOT_OLD)||defined(SD_ROOT_NEW)||defined(SD_ALLOC_OLD)||defined(SD_ALLOC_NEW)
 int removed=0;
 #if defined(SD_ROOT_NEW)||defined(SD_ALLOC_NEW)
 removed=1;
 #endif
 journal();verify(removed,0);ck(!umount("/mnt"),"recovered clean");native(removed,0);stop(1);
#elif defined(SD_ROOT_SINGLE_PREP)||defined(SD_ALLOC_SINGLE_PREP)
 journal();verify(0,0);
 for(unsigned i=0;i<pred;i++){char p[64];path(p,i);ck(!unlink(p),"remove predecessor leaf sibling");}
 verify(0,1);ck(!umount("/mnt"),"clean singleton predecessor fixture");stop(1);
#elif defined(SD_ROOT_SINGLE_REFUSE)||defined(SD_ALLOC_SINGLE_REFUSE)
 journal();verify(0,1);ck(unlink(targetpath)<0&&errno==EOPNOTSUPP,"singleton predecessor leaf refused");verify(0,1);ck(!umount("/mnt"),"clean singleton no-op");native(0,1);stop(1);
#elif defined(SD_ROOT_REFUSE)||defined(SD_ALLOC_REFUSE)
 journal();verify(0,0);ck(unlink(targetpath)<0,"unsafe separator deletion refused");verify(0,0);ck(!umount("/mnt"),"clean no-op");stop(1);
#else
#error variant required
#endif
}
