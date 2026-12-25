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
static void stop(int good){printf("INDEX_SPLIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void path(char *p,unsigned n){snprintf(p,64,DIRPATH "item-%02u.txt",n);}
static int __attribute__((unused)) create(unsigned n){char p[64];path(p,n);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0)return -1;return close(fd);}
static unsigned extra_count;
static void verify(unsigned total){
 DIR *d=opendir(DIRPATH);ck(d!=NULL,"open indexed directory");unsigned seen[100]={0},extras[40]={0},count=0,extra=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 unsigned n;int end=0;char expect[64];
 if(sscanf(e->d_name,"aaa-%u.txt%n",&n,&end)==1&&end&&e->d_name[end]==0){
    snprintf(expect,sizeof(expect),"aaa-%02u.txt",n);
    if(n>=extra_count||strcmp(e->d_name,expect)||extras[n]++)stop(0);
    extra++;continue;
 }
 end=0;
 if(sscanf(e->d_name,"item-%u.txt%n",&n,&end)!=1||!end||n>=total||e->d_name[end])stop(0);
 path(expect,n);if(strcmp(expect+strlen(DIRPATH),e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==total&&extra==extra_count,"exact membership of original and left-branch entries");
 for(unsigned i=0;i<total+extra_count;i++){char p[64];struct stat st;if(i<total)path(p,i);else snprintf(p,sizeof(p),DIRPATH "aaa-%02u.txt",i-total);if(stat(p,&st)||!S_ISREG(st.st_mode)||st.st_size!=0)stop(0);}puts("PASS: empty regular entries all accessible");
}
static void __attribute__((unused)) native(unsigned total){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(total);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IS_BASE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");verify(0);for(unsigned i=0;i<38;i++)ck(!create(i),"create until original allocated leaf full");verify(38);ck(!umount("/mnt"),"full allocated leaf baseline clean");stop(1);
#elif defined(IS_SUCCESS)
 journal();verify(38);ck(!create(38),"39th create splits full INDX leaf");for(unsigned i=39;i<75;i++)ck(!create(i),"post-split create");for(unsigned i=0;i<25;i++){char p[64];snprintf(p,sizeof(p),DIRPATH "aaa-%02u.txt",i);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&!close(fd),"create in nonterminal left branch");}extra_count=25;verify(75);ck(!umount("/mnt"),"clean split unmount");journal();verify(75);ck(!umount("/mnt"),"clean reopen");native(75);stop(1);
#elif defined(IS_FAIL)
 journal();verify(38);ck(create(38)<0&&errno==EIO,"injected split EIO");ck(open(DIRPATH "item-00.txt",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IS_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted split recovery refused");cut();
#elif defined(IS_OLD) || defined(IS_NEW)
 journal();verify(38);ck(!umount("/mnt"),"recovered clean");native(38);stop(1);
#elif defined(IS_REFUSE)
 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){
    ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"stronger mount ownership refusal");stop(1);
 }verify(38);ck(create(38)<0,"unsafe split refused");verify(38);ck(!umount("/mnt"),"no attempted transaction");stop(1);
#else
#error variant required
#endif
}
