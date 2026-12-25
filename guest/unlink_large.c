/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual bounded large last-link deletion 4..11 clusters; local kind57. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <unistd.h>
#define PATH "/mnt/sandbox/alloc.txt"
#define NEW "/mnt/sandbox/reused.txt"
#define B 4096
#ifndef UN_N
#error cluster count required
#endif
static unsigned char expected[12*B],buf[12*B];static size_t size;
static void stop(int good){printf("UNLINK_MANY_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"explicit journal mount");}
#ifndef UN_PATTERN
#error source pattern required
#endif
static void __attribute__((unused)) baseline(void){
 memset(expected,0,sizeof(expected));
#if UN_PATTERN==0
 static const char direct[]="DIRECT-BULK!";memcpy(expected,"base",4);size=(UN_N-1)*B+333;memcpy(expected+size-(sizeof(direct)-1),direct,sizeof(direct)-1);
#elif UN_PATTERN==1
 static const char cross[]="CROSS-BOUNDARY!",bulk[]="BULK-EXTEND-NEW!";memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);memcpy(expected+4090,cross,sizeof(cross)-1);memcpy(expected+4093,"SPAN123",7);size=(UN_N-1)*B+333;memcpy(expected+size-(sizeof(bulk)-1),bulk,sizeof(bulk)-1);
#elif UN_PATTERN==2
 size=UN_N*B;for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+9)%251+1);
#else
#error unknown source pattern
#endif
}
static void __attribute__((unused)) verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"original inode size exact");
 ck(st.st_blocks==(blkcnt_t)(UN_N*8),"original physical allocation exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"original logical contents exact");ck(pread(fd,buf,1,size)==0,"original EOF exact");}
static void __attribute__((unused)) verify(int absent,int reused){
 struct stat st;int fd=open(PATH,O_RDONLY);
 if(absent){ck(fd<0&&errno==ENOENT,"name absent");ck(stat(PATH,&st)<0&&errno==ENOENT,"lookup absent");}
 else {ck(fd>=0,"open original");verify_fd(fd);close(fd);}
 ck(!stat("/mnt/sandbox/truncate.txt",&st),"unrelated sibling retained");
 if(reused){fd=open(NEW,O_RDONLY);ck(fd>=0,"new allocation readable");memset(buf,0xff,sizeof(buf));ck(pread(fd,buf,sizeof(buf),0)==703&&!memcmp(buf+700,"NEW",3),"new allocation contents");for(size_t i=0;i<700;i++)if(buf[i])stop(0);puts("PASS: reused data gap zero");close(fd);}
}
static unsigned long long __attribute__((unused)) native(int absent,int reused){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify(absent,reused);
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(UN_NATIVE_PREP)
 baseline();module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock RW prepare ordinary native file");
 ck(!unlink(PATH),"remove original resident fixture through native filesystem");int fd=open(PATH,O_CREAT|O_EXCL|O_RDWR|O_DSYNC,0644);ck(fd>=0,"create native regular file");
 ck(pwrite(fd,expected,size,0)==(ssize_t)size&&!fsync(fd),"native fully initialize exact mapped data");verify_fd(fd);close(fd);
 ck(!umount("/mnt"),"native clean unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
#elif defined(UN_SUCCESS) || defined(UN_REUSE)
 baseline();unsigned long long before=native(0,0);module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDONLY);ck(fd>=0,"open original mapped file");verify_fd(fd);struct stat st;ck(!fstat(fd,&st),"old inode identity");ino_t old=st.st_ino;
 ck(unlink(PATH)<0&&errno==EBUSY,"open unlink refused without truncation");verify_fd(fd);close(fd);
 ck(!unlink(PATH),"closed mapped last-link atomically deleted");
 int reused=0;
#ifdef UN_REUSE
 fd=open(NEW,O_CREAT|O_RDWR|O_EXCL,0644);ck(fd>=0,"new file after unlink");ck(!fstat(fd,&st)&&st.st_ino!=old,"retired FILE not reused in same mount");
 ck(pwrite(fd,"NEW",3,700)==3&&!fsync(fd),"fresh data allocation after deletion");close(fd);reused=1;
#else
 (void)old;
#endif
 verify(1,reused);fd=open("/mnt/sandbox",O_RDONLY|O_DIRECTORY);ck(fd>=0&&!syncfs(fd),"durable filesystem sync");close(fd);
 ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify(1,reused);ck(!umount("/mnt"),"Rust reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native(1,reused);
 ck(after==before+UN_N-reused,"native statfs confirms released clusters");stop(1);
#elif defined(UN_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify(0,0);
 ck(unlink(PATH)<0&&errno==EIO,"injected unlink transaction EIO");
 ck(open(NEW,O_CREAT|O_WRONLY|O_EXCL,0644)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(UN_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted rollback refuses mount");cut();
#elif defined(UN_RECOVER_OLD) || defined(UN_RECOVER_NEW)
 module("/rust_ntfs.ko");baseline();
#ifdef UN_RECOVER_OLD
 int absent=0;
#else
 int absent=1;
#endif
 mountjournal();verify(absent,0);ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(absent,0);stop(1);
#elif defined(UN_REFUSE) || defined(UN_REFUSE_WIDE) || defined(UN_REFUSE_CAP)
 module("/rust_ntfs.ko");baseline();
#if defined(UN_REFUSE_WIDE) || defined(UN_REFUSE_CAP)
 mountjournal();
#else
 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corruption refused by stronger mount audit");stop(1);}
#endif
 verify(0,0);
#if defined(UN_REFUSE_WIDE) || defined(UN_REFUSE_CAP)
 ck(unlink(PATH)<0&&errno==EOPNOTSUPP,"valid unsupported large geometry refused without deletion");
#else
 ck(unlink(PATH)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe unlink refused");
#endif
 verify(0,0);int fd=open(PATH,O_RDONLY);ck(fd>=0&&!fsync(fd),"preflight does not poison mount");close(fd);ck(!umount("/mnt"),"clean refused unmount");
#if defined(UN_REFUSE_WIDE) || defined(UN_REFUSE_CAP)
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"Rust unload after refusal");native(0,0);
#endif
 stop(1);
#elif defined(UN_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"invalid unlink log or witness refused");stop(1);
#else
#error test mode required
#endif
}
