/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual closed nonresident unlink in existing allocated I30 leaf. */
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
#include <dirent.h>
#define B 4096
#ifndef INR_N
#error cluster count required
#endif
static char path[96];
static unsigned char expected[12*B],buf[12*B];static size_t size;
static void stop(int good){printf("INDEX_NR_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"explicit journal mount");}
static void __attribute__((unused)) baseline(void){
#ifdef INR_REFUSE_SEPARATOR
 snprintf(path,sizeof(path),"/mnt/wideindex/entry-018");
 memset(expected,0,sizeof(expected));size=INR_N==3?3*B:B;
 for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+3*23)%251+1);
#else
 snprintf(path,sizeof(path),"/mnt/wideindex/entry-%03u",INR_N+4);
 memset(expected,0,sizeof(expected));size=INR_N==1?B:INR_N==2?4105:INR_N*B-(INR_N==8?37:0);
 for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+INR_N*23)%251+1);
#endif
}
static void __attribute__((unused)) verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"original inode size exact");
 ck(st.st_blocks==(blkcnt_t)(INR_N*8),"original physical allocation exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"original logical contents exact");ck(pread(fd,buf,1,size)==0,"original EOF exact");}
static void __attribute__((unused)) verify(int absent){
 struct stat st;int fd=open(path,O_RDONLY);if(absent){ck(fd<0&&errno==ENOENT,"name absent");ck(stat(path,&st)<0&&errno==ENOENT,"lookup absent");}
 else {ck(fd>=0,"open original");verify_fd(fd);close(fd);}
 // Verify the identity/content of the other nonresident sibling as well
 // as every untouched directory entry, not only the target's lookup.
 char other[96];unsigned on=INR_N==1?2:1;size_t os=on==1?4096:4105;snprintf(other,sizeof(other),"/mnt/wideindex/entry-%03u",on+4);
 fd=open(other,O_RDONLY);ck(fd>=0&&pread(fd,buf,sizeof(buf),0)==(ssize_t)os,"other mapped sibling retained");for(size_t i=0;i<os;i++)if(buf[i]!=(unsigned char)((i*17+on*23)%251+1))stop(0);close(fd);
 DIR*d=opendir("/mnt/wideindex");ck(d!=NULL,"open index directory");struct dirent*en;unsigned char seen[80]={0};
 while((en=readdir(d))){unsigned i;char tail;if(!strcmp(en->d_name,".")||!strcmp(en->d_name,".."))continue;
  if(sscanf(en->d_name,"entry-%3u%c",&i,&tail)!=1||i>=80||seen[i]++)stop(0);
 }
 closedir(d);for(unsigned i=0;i<80;i++)if(seen[i]!=(i==INR_N+4&&absent?0:1))stop(0);puts("PASS: all other 79 names retained exactly");
}
static unsigned long long __attribute__((unused)) native(int absent){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify(absent);
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(INR_INIT)
 baseline();module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize explicit journal");verify(0);ck(!umount("/mnt"),"clean initialization");stop(1);
#elif defined(INR_SUCCESS)
 baseline();unsigned long long before=native(0);module("/rust_ntfs.ko");mountjournal();
 int fd=open(path,O_RDONLY);ck(fd>=0,"open original mapped file");verify_fd(fd);ck(unlink(path)<0&&errno==EBUSY,"open unlink refused unchanged");verify_fd(fd);close(fd);
 ck(!unlink(path),"actual closed indexed nonresident unlink");verify(1);fd=open("/mnt/wideindex",O_RDONLY|O_DIRECTORY);ck(fd>=0&&!syncfs(fd),"sync durable filesystem");close(fd);
 ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify(1);ck(!umount("/mnt"),"Rust reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native(1);ck(after==before+INR_N,"stock exact released cluster count");stop(1);
#elif defined(INR_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify(0);ck(unlink(path)<0&&errno==EIO,"injected unlink transaction EIO");
 ck(open("/mnt/wideindex/newafterfailed",O_CREAT|O_WRONLY|O_EXCL,0644)<0&&errno==EIO,"failure latch");cut();
#elif defined(INR_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted rollback refuses mount");cut();
#elif defined(INR_RECOVER_OLD) || defined(INR_RECOVER_NEW)
 module("/rust_ntfs.ko");baseline();
#ifdef INR_RECOVER_OLD
 int absent=0;
#else
 int absent=1;
#endif
 mountjournal();verify(absent);ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(absent);stop(1);
#elif defined(INR_REFUSE) || defined(INR_REFUSE_SEPARATOR) || defined(INR_REFUSE_WIDE) || defined(INR_REFUSE_CAP)
 module("/rust_ntfs.ko");baseline();if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){
#if defined(INR_REFUSE_SEPARATOR) || defined(INR_REFUSE_WIDE) || defined(INR_REFUSE_CAP)
 ck(0,"valid unsupported geometry must mount");
#else
 ck(errno==EUCLEAN||errno==EOPNOTSUPP||errno==EIO,"unsafe metadata refused at mount");stop(1);
#endif
  }verify(0);
#ifdef INR_REFUSE_WIDE
 ck(unlink(path)<0&&errno==EOPNOTSUPP,"valid multiple bitmap blocks refused");
#elif defined(INR_REFUSE_CAP)
 ck(unlink(path)<0&&errno==EOPNOTSUPP,"valid 17-block journal plan refused");
#elif defined(INR_REFUSE_SEPARATOR)
 ck(unlink(path)<0&&errno==EOPNOTSUPP,"valid internal separator deletion refused");
#else
 ck(unlink(path)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe indexed unlink refused");
#endif
 verify(0);int fd=open(path,O_RDONLY);ck(fd>=0&&!fsync(fd),"preflight healthy");close(fd);ck(!umount("/mnt"),"clean refusal");stop(1);
#elif defined(INR_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"invalid indexed deletion journal refused");stop(1);
#else
#error test mode required
#endif
}
