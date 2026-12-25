/* SPDX-License-Identifier: GPL-2.0-only */
/* Retained 2..4 allocated clusters, independent native fixtures, actual VFS. */
#define _GNU_SOURCE
#ifdef RNTFS_BATCH_ALLOC_TEST
#define SMALL_JOURNAL_OPTIONS "experimental_journal,experimental_batch_alloc"
#else
#define SMALL_JOURNAL_OPTIONS "experimental_journal"
#endif
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <unistd.h>
#define PATH "/mnt/sandbox/alloc.txt"
#define B 4096
#if defined(MAPPED_PREP3) || defined(MAPPED_THREE) || defined(MAPPED_THREE_FAIL) || defined(MAPPED_THREE_RECOVER_OLD) || defined(MAPPED_THREE_RECOVER_NEW)
#define N 3
#elif defined(MAPPED_PREP4) || defined(MAPPED_FOUR) || defined(MAPPED_FOUR_FAIL) || defined(MAPPED_FOUR_RECOVER_OLD) || defined(MAPPED_FOUR_RECOVER_NEW)
#define N 4
#else
#define N 2
#endif
static unsigned char expected[16384],buf[16384];static size_t size;
static const char payload[]="CROSS-BOUNDARY!";
static void stop(int good){printf("MAPPED_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void __attribute__((unused)) baseline(void){memset(expected,0,sizeof(expected));
 if(N==2){memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);memcpy(expected+4090,payload,sizeof(payload)-1);memcpy(expected+4093,"SPAN123",7);size=4090+sizeof(payload)-1;}
 else{size=N*B;for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+9)%251+1);}
}
static size_t shrink_size(void){return (N-1)*B+1;}
static void __attribute__((unused)) shrunk(void){baseline();size=shrink_size();memset(expected+size,0,sizeof(expected)-size);}
static void __attribute__((unused)) grown(void){baseline();memcpy(expected+7000,"MORE",4);size=7004;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");
 ck(st.st_blocks==N*8,"all original allocated clusters retained");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact initialized bytes and gaps");ck(pread(fd,buf,1,size)==0,"exact EOF");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"stock geometry");printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
#if defined(MAPPED_TWO) || defined(MAPPED_THREE) || defined(MAPPED_FOUR)
static pthread_barrier_t barrier;
static void *append(void *data){int fd=open(PATH,O_WRONLY|O_APPEND);ck(fd>=0,"concurrent append open");int rc=pthread_barrier_wait(&barrier);
 ck(rc==0||rc==PTHREAD_BARRIER_SERIAL_THREAD,"append barrier");ck(write(fd,data,4)==4,"actual bounded O_APPEND");ck(!fsync(fd),"append fsync");close(fd);return NULL;}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(MAPPED_PREP3) || defined(MAPPED_PREP4)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW synthetic prep");
 int fd=open(PATH,O_RDWR|O_TRUNC);ck(fd>=0,"native rebuild target");baseline();
 ck(write(fd,expected,size)==(ssize_t)size,"native exact N cluster allocation payload");ck(!fsync(fd),"native prep fsync");verify_fd(fd);close(fd);
 ck(!umount("/mnt"),"native prep clean unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
#elif defined(MAPPED_TWO) || defined(MAPPED_THREE) || defined(MAPPED_FOUR)
 baseline();unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open existing mapped file");verify_fd(fd);struct stat st;ck(!fstat(fd,&st),"original inode");ino_t ino=st.st_ino;
 ck(!ftruncate(fd,shrink_size()),"positive shrink within last allocated cluster");shrunk();verify_fd(fd);
 ck(!ftruncate(fd,N*B-8),"grow across retained clusters and zero prior truncated tail");size=N*B-8;verify_fd(fd);
 pthread_t a,b;ck(!pthread_barrier_init(&barrier,NULL,2),"append barrier init");ck(!pthread_create(&a,NULL,append,"AAAA")&&!pthread_create(&b,NULL,append,"BBBB"),"start independent O_APPEND writers");
 ck(!pthread_join(a,NULL)&&!pthread_join(b,NULL),"join appenders");pthread_barrier_destroy(&barrier);
 unsigned char suffix[8];ck(pread(fd,suffix,8,N*B-8)==8,"read both appended ranges");
 ck(!memcmp(suffix,"AAAABBBB",8)||!memcmp(suffix,"BBBBAAAA",8),"atomic unique EOF ranges");memcpy(expected+N*B-8,suffix,8);size=N*B;verify_fd(fd);
 ck(!fstat(fd,&st)&&st.st_ino==ino,"same inode and cached mapping");
 ck(!ftruncate(fd,shrink_size()),"shrink within retained allocation");size=shrink_size();memset(expected+size,0,sizeof(expected)-size);verify_fd(fd);
 ck(pwrite(fd,"PWRITE",6,N*B-6)==6,"extend pwrite with zero gap to last cluster");memcpy(expected+N*B-6,"PWRITE",6);size=N*B;verify_fd(fd);
 ck(!ftruncate(fd,N*B),"equal-size no-op");verify_fd(fd);
 ck(ftruncate(fd,49153)<0,"beyond twelve-cluster ceiling refused");verify_fd(fd);
 ck(!fsync(fd),"durable fsync");close(fd);ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native();ck(after==before,"native statfs unchanged");stop(1);
#elif defined(MAPPED_FAIL) || defined(MAPPED_SHRINK_FAIL) || defined(MAPPED_THREE_FAIL) || defined(MAPPED_FOUR_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open retained transaction");
#if defined(MAPPED_SHRINK_FAIL) || defined(MAPPED_THREE_FAIL) || defined(MAPPED_FOUR_FAIL)
 ck(ftruncate(fd,shrink_size())<0&&errno==EIO,"injected retained shrink EIO");
#else
 ck(pwrite(fd,"MORE",4,7000)<0&&errno==EIO,"injected retained growth EIO");
#endif
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further write refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(MAPPED_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(MAPPED_RECOVER_OLD) || defined(MAPPED_RECOVER_NEW) || defined(MAPPED_RECOVER_SHRUNK) || defined(MAPPED_THREE_RECOVER_OLD) || defined(MAPPED_THREE_RECOVER_NEW) || defined(MAPPED_FOUR_RECOVER_OLD) || defined(MAPPED_FOUR_RECOVER_NEW)
 module("/rust_ntfs.ko");
#if defined(MAPPED_RECOVER_SHRUNK) || defined(MAPPED_THREE_RECOVER_NEW) || defined(MAPPED_FOUR_RECOVER_NEW)
 shrunk();
#elif defined(MAPPED_RECOVER_NEW)
 grown();
#else
 baseline();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(MAPPED_REFUSE)
 module("/rust_ntfs.ko");baseline();if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corruption refused by stronger mount audit");stop(1);}verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open corrupt ownership fixture");
 ck(ftruncate(fd,shrink_size())<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe retained cluster shrink refused");verify_fd(fd);ck(!fsync(fd),"preflight not poisoned");close(fd);ck(!umount("/mnt"),"refused clean unmount");stop(1);
#elif defined(MAPPED_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"dishonest checksum-valid log or owner alias refused");stop(1);
#else
#error test mode required
#endif
}
