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
#define DIRPATH "/mnt/sandbox/"
static void stop(int good){printf("INDEX_PROMOTE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void path(char *p,unsigned n){snprintf(p,64,DIRPATH "item-%02u.txt",n);}
static int __attribute__((unused)) create(unsigned n){char p[64];path(p,n);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0)return -1;return close(fd);}
static void verify(unsigned total){
 DIR *d=opendir(DIRPATH);ck(d!=NULL,"open promoted directory");unsigned seen[40]={0},count=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 unsigned n;int end=0;char expect[64];if(sscanf(e->d_name,"item-%u.txt%n",&n,&end)!=1||n>=total||e->d_name[end])stop(0);path(expect,n);if(strcmp(expect+strlen(DIRPATH),e->d_name)||seen[n]++)stop(0);count++;}
 closedir(d);ck(count==total,"exact membership");for(unsigned i=0;i<total;i++){char p[64];struct stat st;path(p,i);if(stat(p,&st)||!S_ISREG(st.st_mode)||st.st_size!=0)stop(0);}puts("PASS: empty regular entries all accessible");
}
static void __attribute__((unused)) native(unsigned total){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(total);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IP_BASE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");verify(0);for(unsigned i=0;i<5;i++)ck(!create(i),"resident create");verify(5);ck(!umount("/mnt"),"resident baseline clean");stop(1);
#elif defined(IP_SUCCESS)
 journal();verify(5);ck(!create(5),"sixth create promotes directory");for(unsigned i=6;i<25;i++)ck(!create(i),"post-promotion create");verify(25);ck(!umount("/mnt"),"clean promoted unmount");journal();verify(25);ck(!umount("/mnt"),"clean reopen");native(25);stop(1);
#elif defined(IP_FAIL)
 journal();verify(5);ck(create(5)<0&&errno==EIO,"injected promotion EIO");ck(open(DIRPATH "item-00.txt",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IP_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted promotion recovery refused");cut();
#elif defined(IP_OLD) || defined(IP_NEW)
 journal();verify(5);ck(!umount("/mnt"),"recovered clean");native(5);stop(1);
#elif defined(IP_REFUSE)
 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){
    ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"stronger mount ownership refusal");stop(1);
 }verify(5);ck(create(5)<0,"unsafe promotion refused");verify(5);ck(!umount("/mnt"),"no attempted transaction");stop(1);
#else
#error variant required
#endif
}
