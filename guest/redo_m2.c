/* SPDX-License-Identifier: GPL-2.0-only */
/* Experimental ordinary fixed-mapping redo tests. Guest PID 1 only. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define BLK 4096
#define PATH "/mnt/large.bin"
static unsigned char expected[255123],actual[255123],buf[3*BLK] __attribute__((unused));
static void stop(int good){printf("REDO_M2_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void baseline(void){
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 for(size_t i=0;i<2*BLK;i++)expected[13+i]=(i*19+73)%251;
}
static void verify(void){
 int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");
 ck(pread(fd,actual,sizeof(actual),0)==sizeof(actual)&&!memcmp(actual,expected,sizeof(actual)),"entire ordinary payload correct");
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==sizeof(actual),"size preserved");close(fd);
}
static void __attribute__((unused)) native(void){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload guest rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent NTFS3 reopen");
 verify();ck(!umount("/mnt"),"native unmount");
}
static void mounted(const char*opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"mount explicit redo");}
static void __attribute__((unused)) cut(void){puts("REDO_M2_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/other",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");baseline();
#ifdef REDO_INIT
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0,"ordinary overwrite refuses reserved anchor");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0,"ordinary RO refuses reserved anchor");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"old undo refuses new anchor geometry");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo")<0,"new zero log requires explicit init");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_init,experimental_journal")<0,"mixed formats refused");
 mounted("experimental_redo_init");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_overwrite")<0,"active shared SB incompatible raw mode refused");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_journal")<0,"active shared SB incompatible undo refused");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_init")<0,"live init refused");
 ck(!mount("/dev/vda","/other","rustntfs",0,"experimental_redo"),"matching shared redo mode");
 ck(!umount("/other"),"unmount second reference");
 ck(access("/mnt/.rustntfs-journal",F_OK)<0,"anchor lookup hidden");
 DIR *dir=opendir("/mnt");ck(dir!=NULL,"root directory");
 struct dirent*e;while((e=readdir(dir)))ck(strcmp(e->d_name,".rustntfs-journal")!=0,"anchor readdir hidden");
 closedir(dir);
 ck(mkdir("/mnt/unsupported-dir",0755)<0,"metadata create refused");
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open existing mapped DATA");
 ck(mmap(NULL,BLK,PROT_READ,MAP_PRIVATE,fd,0)==MAP_FAILED,"mmap refused in redo mode");
 int pipefd[2];ck(!pipe(pipefd),"pipe");
 ck(splice(fd,NULL,pipefd[1],NULL,BLK,0)<0,"splice refused in redo mode");close(pipefd[0]);close(pipefd[1]);
 ck(pwrite(fd,"x",1,sizeof(expected))<0,"growth refused");
 ck(ftruncate(fd,sizeof(expected)-1)<0,"truncate refused");
 int ap=open(PATH,O_RDWR|O_APPEND);ck(ap>=0,"append descriptor");
 ck(write(ap,"x",1)<0,"append refused");close(ap);
 int small=open("/mnt/hello.txt",O_RDWR);ck(small>=0,"open resident file");
 ck(pwrite(small,"x",1,0)<0,"resident mutation refused");close(small);
 for(size_t i=0;i<2*BLK;i++)buf[i]=(i*19+73)%251;
 ck(pwrite(fd,buf,2*BLK,13)==2*BLK,"strict redo partial existing DATA commit");
 ck(!fsync(fd),"fsync committed");close(fd);verify();
 ck(!umount("/mnt"),"unmount clean redo");
 mounted("experimental_redo");verify();ck(!umount("/mnt"),"clean redo reopen");native();stop(1);
#elif defined(REDO_FAIL)
 mounted("experimental_redo");verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open target");
 memset(buf,0xe7,sizeof(buf));
 ck(pwrite(fd,buf,sizeof(buf),0)<0&&errno==EIO,"failed redo commit returns EIO");
 ck(fsync(fd)<0&&errno==EIO,"fsync failure latch");
 ck(pread(fd,actual,BLK,0)<0&&errno==EIO,"read refused on failed redo");
 ck(pwrite(fd,buf,BLK,4*BLK)<0&&errno==EIO,"further writes refused");
 cut();
#elif defined(REDO_RECOVER_OLD) || defined(REDO_RECOVER_NEW)
#ifdef REDO_RECOVER_NEW
 memset(expected,0xe7,sizeof(buf));
#endif
 mounted("experimental_redo");verify();ck(!umount("/mnt"),"recovered clean redo");
 native();stop(1);
#else
#error test mode required
#endif
}
