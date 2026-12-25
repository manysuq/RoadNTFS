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
static void stop(int good){printf("INDEX_DEEPGROW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void path(char *p,unsigned n){snprintf(p,64,ROOT "item-%03u.txt",n);}
static int __attribute__((unused)) create(unsigned n){char p[64];path(p,n);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0)return -1;return close(fd);}
static void verify(unsigned total,unsigned extra){
 DIR *d=opendir(ROOT);ck(d!=NULL,"open indexed parent");unsigned seen[600]={0},extras[60]={0},count=0,ec=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 unsigned n;int end=0;char expect[64];
 if(sscanf(e->d_name,"aaa-%u.txt%n",&n,&end)==1&&end&&e->d_name[end]==0){
    snprintf(expect,sizeof(expect),"aaa-%03u.txt",n);
    if(n>=extra||strcmp(e->d_name,expect)||extras[n]++)stop(0);
    ec++;continue;
 }
 end=0;
 if(sscanf(e->d_name,"item-%u.txt%n",&n,&end)!=1||!end||n>=total||e->d_name[end])stop(0);
 path(expect,n);if(strcmp(expect+strlen(ROOT),e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==total&&ec==extra,"exact old and new leaf membership");
 for(unsigned i=0;i<total+extra;i++){char p[64];struct stat st;if(i<total)path(p,i);else snprintf(p,sizeof(p),ROOT "aaa-%03u.txt",i-total);if(stat(p,&st)||!S_ISREG(st.st_mode)||st.st_size!=0)stop(0);}
 ck(1,"all empty file data accessible");
}
static void __attribute__((unused)) native(unsigned total,unsigned extra){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(total,extra);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IG_LIMIT_PREP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 for(unsigned i=0;i<575;i++){if(create(i)){fprintf(stderr,"FAIL: limit create item %u errno=%d\n",i,errno);stop(0);}}
 verify(575,0);ck(!umount("/mnt"),"clean full bounded 32-node tree");stop(1);
#elif defined(IG_LIMIT_REFUSE)
 journal();verify(575,0);ck(create(575)<0&&errno==ENOSPC,"bounded 32-node allocation limit refused");verify(575,0);ck(!umount("/mnt"),"clean refused limit");native(575,0);stop(1);
#elif defined(IG_MASS)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 for(unsigned i=0;i<500;i++){if(create(i)){fprintf(stderr,"FAIL: mass create item %u errno=%d\n",i,errno);stop(0);}}
 verify(500,0);ck(!umount("/mnt"),"clean 500-file tree");journal();verify(500,0);ck(!umount("/mnt"),"clean mass reopen");native(500,0);stop(1);
#elif defined(IG_ROOT_BASE) || defined(IG_DEEP_BASE)
 unsigned total=89;
 #ifdef IG_DEEP_BASE
 total=107;
 #endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 for(unsigned i=0;i<total;i++){if(create(i)){fprintf(stderr,"FAIL: create item %u errno=%d\n",i,errno);stop(0);}}
 verify(total,0);ck(!umount("/mnt"),"clean growth baseline");stop(1);
#elif defined(IG_ROOT_SUCCESS) || defined(IG_DEEP_SUCCESS)
 unsigned total=89;
 #ifdef IG_DEEP_SUCCESS
 total=107;
 #endif
 journal();verify(total,0);
 for(unsigned i=total;i<140;i++){if(create(i)){fprintf(stderr,"FAIL: grow create item %u errno=%d\n",i,errno);stop(0);}}
 for(unsigned i=0;i<30;i++){char p[64];snprintf(p,sizeof(p),ROOT "aaa-%03u.txt",i);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0){fprintf(stderr,"FAIL: nonterminal create %u errno=%d\n",i,errno);stop(0);}close(fd);}
 verify(140,30);ck(!umount("/mnt"),"clean depth2 unmount");journal();verify(140,30);ck(!umount("/mnt"),"clean reopen");native(140,30);stop(1);
#elif defined(IG_ROOT_FAIL) || defined(IG_DEEP_FAIL)
 unsigned total=89;
 #ifdef IG_DEEP_FAIL
 total=107;
 #endif
 journal();verify(total,0);ck(create(total)<0&&errno==EIO,"injected structural growth EIO");ck(open(ROOT "item-000.txt",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IG_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted growth recovery refused");cut();
#elif defined(IG_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"forged growth recovery refused");stop(1);
#elif defined(IG_ROOT_OLD) || defined(IG_ROOT_NEW) || defined(IG_DEEP_OLD) || defined(IG_DEEP_NEW)
 unsigned total=89;
 #if defined(IG_DEEP_OLD) || defined(IG_DEEP_NEW)
 total=107;
 #endif
 journal();verify(total,0);ck(!umount("/mnt"),"recovered clean");native(total,0);stop(1);
#elif defined(IG_ROOT_REFUSE) || defined(IG_DEEP_REFUSE)
 unsigned total=89;
 #ifdef IG_DEEP_REFUSE
 total=107;
 #endif
 journal();verify(total,0);ck(create(total)<0,"unsafe structural growth refused");verify(total,0);ck(!umount("/mnt"),"clean no-op");stop(1);
#else
#error variant required
#endif
}
