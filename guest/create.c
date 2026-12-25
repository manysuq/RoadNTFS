/* SPDX-License-Identifier: GPL-2.0-only */
/* Bounded resident create test, only disposable VM PID 1. */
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
static void stop(int good){printf("CREATE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void empty(const char *name){
 char p[128];snprintf(p,sizeof(p),ROOT "%s",name);
 int fd=open(p,O_RDONLY);ck(fd>=0,"lookup created empty resident file");
 char b;struct stat st;ck(read(fd,&b,1)==0&&!fstat(fd,&st)&&st.st_size==0,"empty resident file exact");close(fd);}
static void __attribute__((unused)) list(int gamma){
 DIR *dir=opendir(ROOT);ck(dir!=NULL,"open resident I30 directory");unsigned count=0,mask=0;struct dirent *e;
 while((e=readdir(dir))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 count++;if(!strcmp(e->d_name,"alpha.txt"))mask|=1;else if(!strcmp(e->d_name,"zeta.txt"))mask|=2;else if(!strcmp(e->d_name,"gamma.txt"))mask|=4;else stop(0);}
 closedir(dir);ck(count==(unsigned)(gamma?3:2)&&mask==(unsigned)(gamma?7:3),"directory index exact");
 empty("alpha.txt");empty("zeta.txt");if(gamma)empty("gamma.txt");
 else ck(access(ROOT "gamma.txt",F_OK)<0,"no incomplete create visible");
}
static void __attribute__((unused)) native(int gamma){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 after metadata create");
 list(gamma);ck(!umount("/mnt"),"native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(CREATE_INIT)
 mountjournal("experimental_journal_init");
 int fd=open(ROOT "zeta.txt",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"create empty zeta");close(fd);
 fd=open(ROOT "alpha.txt",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"create sorted alpha before zeta");close(fd);
 list(0);empty("ALPHA.TXT");
 ck(open(ROOT "Alpha.TXT",O_CREAT|O_EXCL|O_WRONLY,0644)<0&&errno==EEXIST,"duplicate folded create refused");
 ck(open(ROOT "CON",O_CREAT|O_EXCL|O_WRONLY,0644)<0,"reserved device name refused");
 ck(open(ROOT "private.txt",O_CREAT|O_EXCL|O_WRONLY,0600)<0,"more restrictive unsupported mode refused");
 ck(open("/mnt/root-file",O_CREAT|O_EXCL|O_WRONLY,0644)<0,"root create refused");
 ck(!umount("/mnt"),"clean create unmount");
 mountjournal("experimental_journal");list(0);ck(!umount("/mnt"),"clean journal reopen");
 native(0);stop(1);
#elif defined(CREATE_FAIL)
 mountjournal("experimental_journal");list(0);
 int fd=open(ROOT "gamma.txt",O_CREAT|O_EXCL|O_WRONLY,0644);
 if(fd>=0){close(fd);list(1);ck(!umount("/mnt"),"completed create unmount");native(1);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(fd<0&&errno==EIO,"injected create transaction failure returned EIO");
 ck(open(ROOT "after.txt",O_CREAT|O_EXCL|O_WRONLY,0644)<0,"further create refused until recovery");
 cut();
#elif defined(CREATE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected create recovery mount refused");
 cut();
#elif defined(CREATE_RECOVER_OLD) || defined(CREATE_RECOVER_NEW)
 int gamma=0;
#ifdef CREATE_RECOVER_NEW
 gamma=1;
#endif
 mountjournal("experimental_journal");list(gamma);ck(!umount("/mnt"),"recovered create journal clean");
 native(gamma);stop(1);
#else
#error test mode required
#endif
}
