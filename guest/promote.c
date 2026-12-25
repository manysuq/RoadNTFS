/* SPDX-License-Identifier: GPL-2.0-only */
/* Direct resident promotion (old=0) and large-map extension (old>=5). */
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
#define B 4096
#ifdef RNTFS_BATCH_ALLOC_TEST
#define JOURNAL_OPTIONS "experimental_journal,experimental_batch_alloc"
#else
#define JOURNAL_OPTIONS "experimental_journal"
#endif
#ifndef PROMOTE_OLD
#error old cluster count required
#endif
#ifndef PROMOTE_NEW
#error new cluster count required
#endif
static const char *path="/mnt/sandbox/alloc.txt";
static unsigned char expected[12*B],buf[12*B],input[12*B];static size_t size,clusters;
static const char direct[]="DIRECT-BULK!";
static void stop(int good){printf("PROMOTE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"explicit journal mount (" JOURNAL_OPTIONS ")");}
static void __attribute__((unused)) baseline(void){
 memset(expected,0,sizeof(expected));clusters=PROMOTE_OLD;memcpy(expected,"base",4);size=4;
 if(PROMOTE_OLD>0){size=(PROMOTE_OLD-1)*B+333;
#ifdef PROMOTE_FRAGMENT
  static const char cross[]="CROSS-BOUNDARY!",bulk[]="BULK-EXTEND-NEW!";
  memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);memcpy(expected+4090,cross,sizeof(cross)-1);memcpy(expected+4093,"SPAN123",7);
  memcpy(expected+size-(sizeof(bulk)-1),bulk,sizeof(bulk)-1);
#else
  memcpy(expected+size-(sizeof(direct)-1),direct,sizeof(direct)-1);
#endif
 }
}
static size_t __attribute__((unused)) final_size(void){return (PROMOTE_NEW-1)*B+333;}
static void __attribute__((unused)) final_pwrite(void){size=final_size();clusters=PROMOTE_NEW;memcpy(expected+size-(sizeof(direct)-1),direct,sizeof(direct)-1);}
static void __attribute__((unused)) final_truncate(void){size=final_size();clusters=PROMOTE_NEW;}
static void __attribute__((unused)) final_append(void){size_t end=final_size();for(size_t i=0;i<end-size;i++)input[i]=(unsigned char)((i*17+9)%251+1);memcpy(expected+size,input,end-size);size=end;clusters=PROMOTE_NEW;}
static void __attribute__((unused)) verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");ck(st.st_blocks==(blkcnt_t)(clusters*8),"physical allocated sectors exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes, preserved prefix and zero gap");ck(pread(fd,buf,1,size)==0,"EOF exact");}
static void __attribute__((unused)) verify(void){int fd=open(path,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(int absent){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");
 if(absent)ck(access(path,F_OK)<0&&errno==ENOENT,"new file absent in original fixture");else verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(PROMOTE_PWRITE) || defined(PROMOTE_TRUNCATE) || defined(PROMOTE_APPEND) || defined(PROMOTE_NEWFILE)
 baseline();int absent=0;
#ifdef PROMOTE_NEWFILE
 path="/mnt/sandbox/direct.bin";absent=1;memset(expected,0,sizeof(expected));size=0;clusters=0;
#endif
 unsigned long long before=native(absent);module("/rust_ntfs.ko");mountjournal();int fd=open(path,absent?(O_CREAT|O_EXCL|O_RDWR|O_DSYNC):(O_RDWR|O_DSYNC),0644);ck(fd>=0,"open/create original inode");verify_fd(fd);
 struct stat st;ck(!fstat(fd,&st),"original inode");ino_t ino=st.st_ino;
#if defined(PROMOTE_TRUNCATE)
 ck(!ftruncate(fd,final_size()),"direct ftruncate promotion or extension");final_truncate();
#elif defined(PROMOTE_APPEND)
 size_t count=final_size()-size;for(size_t i=0;i<count;i++)input[i]=(unsigned char)((i*17+9)%251+1);
 int af=open(path,O_WRONLY|O_APPEND|O_DSYNC);ck(af>=0,"open O_APPEND writer");ck(write(af,input,count)==(ssize_t)count&&!fsync(af),"one actual O_APPEND bulk promotion or extension");close(af);final_append();
#elif defined(PROMOTE_NEWFILE)
 size_t count=final_size();for(size_t i=0;i<count;i++)input[i]=(unsigned char)((i*17+9)%251+1);
 ck(write(fd,input,count)==(ssize_t)count,"single large write on newly created resident file");final_append();
#else
 ck(pwrite(fd,direct,sizeof(direct)-1,final_size()-(sizeof(direct)-1))==(ssize_t)(sizeof(direct)-1),"actual far-offset promotion/extension");final_pwrite();
#endif
 verify_fd(fd);ck(!fstat(fd,&st)&&st.st_ino==ino,"same live inode after new physical map");verify();
 ck(ftruncate(fd,49153)<0&&errno==EOPNOTSUPP,"beyond twelve-cluster limit refused");verify_fd(fd);ck(!fsync(fd),"durable fsync");close(fd);
 ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native(0);
 ck(before==after+PROMOTE_NEW-PROMOTE_OLD,"native statfs exact allocated cluster delta");stop(1);
#elif defined(PROMOTE_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"open transaction");
 ck(pwrite(fd,direct,sizeof(direct)-1,final_size()-(sizeof(direct)-1))<0&&errno==EIO,"injected growth EIO");ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further writes refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(PROMOTE_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(PROMOTE_RECOVER_OLD) || defined(PROMOTE_RECOVER_NEW)
 module("/rust_ntfs.ko");baseline();
#ifdef PROMOTE_RECOVER_NEW
 final_pwrite();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native(0);stop(1);
#elif defined(PROMOTE_REFUSE)
 module("/rust_ntfs.ko");baseline();if(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0){ck(errno==EUCLEAN||errno==EOPNOTSUPP||errno==EIO,"unsafe metadata refused at mount");stop(1);}
 verify();int fd=open(path,O_RDWR);ck(fd>=0,"open unsafe fixture");
 ck(pwrite(fd,direct,sizeof(direct)-1,final_size()-(sizeof(direct)-1))<0&&(errno==EUCLEAN||errno==EOPNOTSUPP||errno==ENOSPC),"unsafe promotion/extension refused");
 verify_fd(fd);ck(!fsync(fd),"preflight does not poison mount");close(fd);ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#elif defined(PROMOTE_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0,"invalid promotion/extension log refused");stop(1);
#else
#error test mode required
#endif
}
