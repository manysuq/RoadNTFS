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
#define NEWNAME "entry-015-new"
static void stop(int good){printf("INDEX_CREATE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"mount journal");}
static void __attribute__((unused)) verify(int created){
 DIR *d=opendir(DIRPATH);ck(d!=NULL,"open wide I30 directory");unsigned seen[80]={0},count=0,newcount=0;struct dirent *e;
 while((e=readdir(d))){
   if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
   if(!strcmp(e->d_name,NEWNAME)){newcount++;continue;}
   unsigned n;int end=0;char expected[32];if(sscanf(e->d_name,"entry-%u%n",&n,&end)!=1||n>=80||e->d_name[end])stop(0);
   snprintf(expected,sizeof(expected),"entry-%03u",n);if(strcmp(expected,e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==80&&newcount==(unsigned)created,"exact directory membership, originals unchanged");
 for(unsigned i=0;i<80;i++){char p[64],b;struct stat st;snprintf(p,sizeof(p),DIRPATH "entry-%03u",i);int fd=open(p,O_RDONLY);if(fd<0||fstat(fd,&st)||st.st_size!=0||read(fd,&b,1)!=0)stop(0);close(fd);}
 puts("PASS: every pre-existing empty inode readable");
 if(created){char b;struct stat st;int fd=open(DIRPATH NEWNAME,O_RDONLY);ck(fd>=0&&!fstat(fd,&st)&&S_ISREG(st.st_mode)&&st.st_size==0&&read(fd,&b,1)==0,"new empty resident file exact");close(fd);}
 else ck(access(DIRPATH NEWNAME,F_OK)<0&&errno==ENOENT,"new name absent");
}
static void __attribute__((unused)) native(int created){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(created);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IC_BASE)
 journal("experimental_journal_init");verify(0);ck(!umount("/mnt"),"initialized clean journal");stop(1);
#elif defined(IC_SUCCESS)
 journal("experimental_journal");verify(0);
 int fd=open(DIRPATH NEWNAME,O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"actual nonresident I30 leaf create");close(fd);verify(1);
 ck(open(DIRPATH "ENTRY-015-NEW",O_CREAT|O_EXCL|O_WRONLY,0644)<0&&errno==EEXIST,"folded duplicate create refused");
 ck(open(DIRPATH "NUL",O_CREAT|O_EXCL|O_WRONLY,0644)<0,"reserved name refused");
 ck(!umount("/mnt"),"clean unmount");journal("experimental_journal");verify(1);ck(!umount("/mnt"),"clean reopen");native(1);stop(1);
#elif defined(IC_FAIL)
 journal("experimental_journal");verify(0);int fd=open(DIRPATH NEWNAME,O_CREAT|O_EXCL|O_WRONLY,0644);
 if(fd>=0){close(fd);verify(1);ck(!umount("/mnt"),"operation completed beyond injected ordinal");puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(errno==EIO,"injected create EIO");
 ck(open(DIRPATH "entry-000",O_RDONLY)<0&&errno==EIO,"transaction failure latch");cut();
#elif defined(IC_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted recovery mount refused");cut();
#elif defined(IC_OLD) || defined(IC_NEW)
 int created=0;
 #ifdef IC_NEW
 created=1;
 #endif
 journal("experimental_journal");verify(created);ck(!umount("/mnt"),"recovered clean");native(created);stop(1);
#elif defined(IC_REFUSE)

 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){
   ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at stronger mount preflight");stop(1);
 }
 
 ck(open(DIRPATH NEWNAME,O_CREAT|O_EXCL|O_WRONLY,0644)<0,"malformed or crosslinked index creation refused");
 printf("REFUSAL_ERRNO=%d\n",errno);
 ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#elif defined(IC_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"invalid recovery overlay refused");stop(1);
#else
#error variant required
#endif
}
