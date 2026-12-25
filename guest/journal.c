/* SPDX-License-Identifier: GPL-2.0-only */
/* Custom undo log integration tests, guest PID 1 only. */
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
#define INIT_OFF 13
#define INIT_LEN (2*BLK)
#define FAULT_OFF 0
#define FAULT_LEN (3*BLK)
#define PATH "/mnt/large.bin"
static unsigned char expected[255123],b[255123];
static unsigned char newbuf[FAULT_LEN] __attribute__((unused));
static void stop(int good){printf("JOURNAL_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void baseline(void){
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 for(size_t i=0;i<INIT_LEN;i++)expected[INIT_OFF+i]=(i*19+73)%251;
}
static void __attribute__((unused)) verify(void){
 int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");
 ck(pread(fd,b,sizeof(b),0)==sizeof(b)&&!memcmp(b,expected,sizeof(b)),"entire ordinary payload correct");
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==sizeof(b),"size preserved");
 close(fd);
}
static void __attribute__((unused)) cut(void){
 puts("JOURNAL_POWER_CUT_READY");fflush(stdout);
 // Host kills only this disposable QEMU process. No sync or umount here.
 for(;;)pause();
}
static void mounted(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"mount explicit journal");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");
 baseline();
#if defined(JOURNAL_INIT)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0,"ordinary overwrite cannot bypass reserved journal");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0,"ordinary RO cannot bypass reserved journal");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"zero header requires explicit init");
 mounted("experimental_journal_init");
 ck(access("/mnt/.rustntfs-journal",F_OK)<0,"journal lookup hidden");
 DIR *dir=opendir("/mnt");ck(dir!=NULL,"open root directory");
 struct dirent *e;while((e=readdir(dir)))ck(strcmp(e->d_name,".rustntfs-journal")!=0,"journal readdir hidden");
 closedir(dir);
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open existing data");
 void *m=mmap(NULL,BLK,PROT_READ,MAP_PRIVATE,fd,0);ck(m==MAP_FAILED,"journal phase mmap refused");
 for(size_t i=0;i<INIT_LEN;i++)newbuf[i]=(i*19+73)%251;
 ck(pwrite(fd,newbuf,INIT_LEN,INIT_OFF)==INIT_LEN,"undo-logged partial data transaction committed");
 ck(!fsync(fd),"fsync committed");close(fd);verify();
 ck(!umount("/mnt"),"unmount committed journal");
 mounted("experimental_journal");verify();ck(!umount("/mnt"),"clean reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent NTFS3 reopen");
 verify();ck(!umount("/mnt"),"native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 stop(1);
#elif defined(JOURNAL_FAIL)
 mounted("experimental_journal");verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open transaction target");
 memset(newbuf,0xe7,sizeof(newbuf));
 ck(pwrite(fd,newbuf,sizeof(newbuf),FAULT_OFF)<0&&errno==EIO,"failed transaction reports EIO not short committed prefix");
 ck(fsync(fd)<0&&errno==EIO,"journal failure latch");
 ck(pwrite(fd,newbuf,BLK,4*BLK)<0&&errno==EIO,"further writes refused");
 ck(pread(fd,b,BLK,0)<0&&errno==EIO,"reads refused until recovery");
 cut();
#elif defined(JOURNAL_READ_FAIL)
 /* No prior file read: force old-data capture to fetch actual disk blocks. */
 mounted("experimental_journal");
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open old-data capture target");
 memset(newbuf,0xe7,sizeof(newbuf));
 ck(pwrite(fd,newbuf,sizeof(newbuf),FAULT_OFF)<0&&errno==EIO,"old-data capture EIO");
 ck(fsync(fd)<0&&errno==EIO,"journal failure latch");
 ck(pwrite(fd,newbuf,BLK,4*BLK)<0&&errno==EIO,"further writes refused");
 ck(pread(fd,b,BLK,0)<0&&errno==EIO,"reads refused until recovery");
 cut();
#elif defined(JOURNAL_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected rollback I/O failure refuses mount");
 cut();
#elif defined(JOURNAL_RECOVER)
 mounted("experimental_journal");verify();ck(!umount("/mnt"),"journal rollback/clean mount unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock NTFS3 after recovery");
 verify();ck(!umount("/mnt"),"stock unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 stop(1);
#else
#error test mode required
#endif
}
