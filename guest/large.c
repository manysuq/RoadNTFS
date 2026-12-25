/* SPDX-License-Identifier: GPL-2.0-only */
/* Large-map kind47/48 retain, release suffix and convert to empty. */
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
#include <pthread.h>
#define PATH "/mnt/sandbox/alloc.txt"
#define B 4096
#ifdef RNTFS_BATCH_ALLOC_TEST
#define JOURNAL_OPTIONS "experimental_journal,experimental_batch_alloc"
#else
#define JOURNAL_OPTIONS "experimental_journal"
#endif
#ifndef LARGE_PREFIX
#error original bulk prefix required
#endif
#ifndef LARGE_N
#error old cluster count required
#endif
#ifndef LARGE_KEEP
#error retained cluster count required
#endif
static unsigned char expected[12*B],buf[12*B];static size_t size,clusters;
static const char payload[]="CROSS-BOUNDARY!";
static const char bulk[]="BULK-EXTEND-NEW!";
static void stop(int good){printf("LARGE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS),"explicit journal mount (" JOURNAL_OPTIONS ")");}
static void __attribute__((unused)) baseline(void){
 memset(expected,0,sizeof(expected));clusters=LARGE_N;
 memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);
 if(LARGE_PREFIX>=2){memcpy(expected+4090,payload,sizeof(payload)-1);memcpy(expected+4093,"SPAN123",7);}
 if(LARGE_PREFIX>=3)memcpy(expected+8190,payload,sizeof(payload)-1);
 if(LARGE_PREFIX>=4)memcpy(expected+12288,payload,sizeof(payload)-1);
 size=(LARGE_N-1)*B+333;memcpy(expected+size-(sizeof(bulk)-1),bulk,sizeof(bulk)-1);
}
static size_t __attribute__((unused)) same_size(void){return (LARGE_N-1)*B+233;}
static size_t __attribute__((unused)) tail_size(void){return (LARGE_KEEP-1)*B+123;}
static void __attribute__((unused)) result(size_t new_size){size=new_size;clusters=(size+B-1)/B;memset(expected+size,0,sizeof(expected)-size);}
static void __attribute__((unused)) verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");ck(st.st_blocks==(blkcnt_t)(clusters*8),"physical allocated sectors exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes and zero gap");ck(pread(fd,buf,1,size)==0,"EOF exact");}
static void __attribute__((unused)) verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
#if defined(LARGE_APPEND)
static void*append_worker(void*arg){unsigned char bytes[16];memset(bytes,*(unsigned char*)arg,sizeof(bytes));int fd=open(PATH,O_WRONLY|O_APPEND|O_DSYNC);if(fd<0)return (void*)1;
 for(int i=0;i<8;i++){if(write(fd,bytes,sizeof(bytes))!=(ssize_t)sizeof(bytes)){close(fd);return (void*)1;}}close(fd);return NULL;}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(LARGE_SAME) || defined(LARGE_APPEND) || defined(LARGE_TAIL) || defined(LARGE_ZERO) || defined(LARGE_ZERO_TRUNC) || defined(LARGE_REALLOC)
 baseline();unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open original large mapped file");verify_fd(fd);struct stat st;ck(!fstat(fd,&st),"old inode");ino_t ino=st.st_ino;
#if defined(LARGE_SAME)
 ck(!ftruncate(fd,same_size()),"positive shrink within last allocated cluster");result(same_size());verify_fd(fd);
 ck(!ftruncate(fd,clusters*B),"same-count extension exposes zero old tail");size=clusters*B;verify_fd(fd);
#elif defined(LARGE_APPEND)
 size_t old=size;unsigned char a='A',b='B';pthread_t t[2];ck(!pthread_create(&t[0],NULL,append_worker,&a)&&!pthread_create(&t[1],NULL,append_worker,&b),"concurrent O_APPEND writers");
 void*x,*y;ck(!pthread_join(t[0],&x)&&!pthread_join(t[1],&y)&&!x&&!y,"all concurrent appends complete");
 ck(!fstat(fd,&st)&&st.st_size==(off_t)(old+256)&&st.st_blocks==(blkcnt_t)(clusters*8),"concurrent appended exact length and unchanged allocation");
 ck(pread(fd,buf,old+256,0)==(ssize_t)(old+256)&&!memcmp(buf,expected,old),"append preserves prefix");unsigned counts[2]={0};
 for(size_t i=old;i<old+256;i+=16){unsigned char c=buf[i];ck(c=='A'||c=='B',"whole append token");counts[c=='B']++;for(size_t j=0;j<16;j++)if(buf[i+j]!=c)stop(0);}
 ck(counts[0]==8&&counts[1]==8,"all 16 atomic tokens once");memcpy(expected+old,buf+old,256);size=old+256;verify_fd(fd);
#elif defined(LARGE_TAIL)
 ck(!ftruncate(fd,tail_size()),"actual trailing cluster release");result(tail_size());verify_fd(fd);
 ck(!ftruncate(fd,clusters*B),"regrow retained prefix and zero EOF slack");size=clusters*B;verify_fd(fd);
#elif defined(LARGE_ZERO_TRUNC)
 int tr=open(PATH,O_WRONLY|O_TRUNC);ck(tr>=0,"actual O_TRUNC frees large mapping");close(tr);result(0);verify_fd(fd);
#else
 ck(!ftruncate(fd,0),"actual zero truncate frees whole large mapping");result(0);verify_fd(fd);
#ifdef LARGE_REALLOC
 ck(pwrite(fd,"NEW",3,700)==3,"same old FD re-promotes empty resident");memcpy(expected+700,"NEW",3);size=703;clusters=1;verify_fd(fd);
 int tr=open(PATH,O_WRONLY|O_TRUNC);ck(tr>=0,"re-promoted inode second O_TRUNC");close(tr);result(0);verify_fd(fd);
#endif
#endif
 ck(!fstat(fd,&st)&&st.st_ino==ino,"same live inode after lifecycle change");verify();ck(!ftruncate(fd,size),"equal size no-op");ck(!fsync(fd),"durable fsync");close(fd);
 ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native();ck(after==before+LARGE_N-clusters,"native statfs confirms exact released/unchanged clusters");stop(1);
#elif defined(LARGE_FAIL_SAME) || defined(LARGE_FAIL_TAIL) || defined(LARGE_FAIL_ZERO)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open lifecycle transaction");
#ifdef LARGE_FAIL_SAME
 size_t target=same_size();
#elif defined(LARGE_FAIL_TAIL)
 size_t target=tail_size();
#else
 size_t target=0;
#endif
 ck(ftruncate(fd,target)<0&&errno==EIO,"injected lifecycle EIO");ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further writes refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(LARGE_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(LARGE_RECOVER_OLD) || defined(LARGE_RECOVER_SAME) || defined(LARGE_RECOVER_TAIL) || defined(LARGE_RECOVER_ZERO)
 module("/rust_ntfs.ko");baseline();
#ifdef LARGE_RECOVER_SAME
 result(same_size());
#elif defined(LARGE_RECOVER_TAIL)
 result(tail_size());
#elif defined(LARGE_RECOVER_ZERO)
 result(0);
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(LARGE_REFUSE_SAME) || defined(LARGE_REFUSE_TAIL) || defined(LARGE_REFUSE_ZERO) || defined(LARGE_REFUSE_WIDE_TAIL) || defined(LARGE_REFUSE_WIDE_ZERO)
 module("/rust_ntfs.ko");baseline();
 if(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0){
#if defined(LARGE_REFUSE_WIDE_TAIL) || defined(LARGE_REFUSE_WIDE_ZERO)
 ck(0,"valid multiple bitmap fixture must mount");
#else
 ck(errno==EUCLEAN||errno==EOPNOTSUPP||errno==EIO,"unsafe metadata refused at mount");stop(1);
#endif
 }
 verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open unsupported/unsafe fixture");
#if defined(LARGE_REFUSE_SAME)
 size_t target=same_size();
#elif defined(LARGE_REFUSE_TAIL) || defined(LARGE_REFUSE_WIDE_TAIL)
 size_t target=tail_size();
#else
 size_t target=0;
#endif
#if defined(LARGE_REFUSE_WIDE_TAIL) || defined(LARGE_REFUSE_WIDE_ZERO)
 ck(ftruncate(fd,target)<0&&errno==EOPNOTSUPP,"valid multiple changed bitmap blocks refused");
#else
 ck(ftruncate(fd,target)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe lifecycle refused");
#endif
 verify_fd(fd);ck(!fsync(fd),"preflight does not poison mount");close(fd);ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#elif defined(LARGE_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,JOURNAL_OPTIONS)<0,"invalid lifecycle log refused");stop(1);
#else
#error test mode required
#endif
}
