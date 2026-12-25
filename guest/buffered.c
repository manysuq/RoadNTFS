/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional deferred journal data window: actual power cuts and sync semantics. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <unistd.h>
#define BLK 4096
#define LEN 255123
#define A "/mnt/large.bin"
#define B "/mnt/other.bin"
#define OPT "experimental_buffered_data"
static unsigned char expected[LEN], got[LEN];
static void stop(int good){printf("BUFFERED_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("BUFFERED_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountj(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit raw buffered mount");}
static void initial(void){for(size_t i=0;i<LEN;i++)expected[i]=(i*37+(i>>9)+13)%251;}
static void __attribute__((unused)) apply(unsigned char *dst,int phase,size_t off,size_t size){
 for(size_t j=0;j<size;j++)dst[off+j]=(j*19+phase*37+73)%251;
}
static void __attribute__((unused)) write_pattern(int fd,int phase,size_t off,size_t size){
 unsigned char buf[8192];ck(size<=sizeof(buf),"bounded test payload");
 for(size_t j=0;j<size;j++)buf[j]=(j*19+phase*37+73)%251;
 ck(pwrite(fd,buf,size,off)==(ssize_t)size,"accepted buffered pwrite");
}
static void __attribute__((unused)) stage(int fd){
 write_pattern(fd,0,17,8192);
 write_pattern(fd,1,BLK+123,5000);
 write_pattern(fd,2,3*BLK,BLK);
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==LEN,"fixed length");
}
static void __attribute__((unused)) expected_stage(void){
 initial();apply(expected,0,17,8192);apply(expected,1,BLK+123,5000);apply(expected,2,3*BLK,BLK);
}
static void __attribute__((unused)) verify(int fd){
 ck(pread(fd,got,LEN,0)==LEN&&!memcmp(got,expected,LEN),"exact entire file");
}
static void __attribute__((unused)) verify_path(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0,"open verify");verify(fd);close(fd);}
struct worker{int i;};
static __attribute__((unused)) void *worker(void *arg){
 struct worker *w=arg;int fd=open(w->i%2?B:A,O_RDWR);
 if(fd<0) return (void*)1;
 for(int k=0;k<16;k++){
  unsigned char data[257];for(int j=0;j<257;j++)data[j]=(w->i*17+k*11+j*5)%251;
  size_t off=16*BLK+(w->i/2)*65536+k*BLK+123;
  if(pwrite(fd,data,sizeof(data),off)!=sizeof(data)){close(fd);return (void*)1;}
 }
 close(fd);return NULL;
}
static void __attribute__((unused)) stress_expected(int file){
 initial();
 for(int i=file;i<4;i+=2)for(int k=0;k<16;k++){
  size_t off=16*BLK+(i/2)*65536+k*BLK+123;
  for(int j=0;j<257;j++)expected[off+j]=(i*17+k*11+j*5)%251;
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");
#if defined(BUFFERED_REJECT)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_buffered_data,experimental_journal")<0,"raw buffered and journal cannot coexist");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_buffered_data,experimental_deferred_data")<0,"raw buffered and strict defer cannot coexist");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,OPT)<0,"buffered cannot be readonly");
 mkdir("/othermnt",0755);
 mountj("experimental_overwrite");
 ck(mount("/dev/vda","/othermnt","rustntfs",0,OPT)<0&&errno==EBUSY,"cannot switch existing synchronous superblock to buffered");
 ck(!umount("/mnt"),"sync mode unmount");
 mountj(OPT);
 ck(mount("/dev/vda","/othermnt","rustntfs",0,"experimental_overwrite")<0&&errno==EBUSY,"cannot silently inherit buffered mode");
 ck(!umount("/mnt"),"buffered mode unmount");
#elif defined(BUFFERED_MARKER)
 ck(mount("/dev/vda","/mnt","rustntfs",0,OPT)<0,"reserved journal marker prevents raw buffered access");
#elif defined(BUFFERED_NATIVE)
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native read-only after raw buffered cut");
 const char *names[]={A,B};
 for(int i=0;i<2;i++){int fd=open(names[i],O_RDONLY);struct stat st;
  ck(fd>=0&&!fstat(fd,&st)&&st.st_size==LEN&&pread(fd,got,LEN,0)==LEN,"native exact file size/readable");close(fd);}
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");stop(1);
#elif defined(BUFFERED_SPARSE_BEFORE)||defined(BUFFERED_SPARSE_FSYNC)
 mountj(OPT);int fd=open("/mnt/sparse.bin",O_RDWR);ck(fd>=0,"open true sparse file");
 write_pattern(fd,41,13,37);
 write_pattern(fd,42,1024*1024+7,19);
 unsigned char gap[BLK]={0};
 ck(pwrite(fd,gap,BLK,4096)<0&&errno==EOPNOTSUPP,"hole write refused");
 ck(pwrite(fd,gap,20,4090)<0&&errno==EOPNOTSUPP,"cross-hole write refused");
 #ifdef BUFFERED_SPARSE_FSYNC
 ck(!fsync(fd),"sparse islands fsync");
 ck(pread(fd,gap,BLK,4096)==BLK,"hole readable");
 for(size_t i=0;i<BLK;i++)if(gap[i])ck(0,"hole byte modified");
 ck(1,"hole remains zero");
 #endif
 cut();
#elif defined(BUFFERED_STRESS)
 mountj(OPT);
 pthread_t threads[4];struct worker args[4];
 for(int i=0;i<4;i++){args[i].i=i;ck(!pthread_create(&threads[i],NULL,worker,&args[i]),"spawn writer");}
 for(int i=0;i<4;i++){void *ret;ck(!pthread_join(threads[i],&ret)&&!ret,"join successful writer");}
 int fd=open(A,O_RDONLY);ck(fd>=0&&!syncfs(fd),"stress syncfs");close(fd);
 stress_expected(0);verify_path(A);stress_expected(1);verify_path(B);
 ck(!umount("/mnt"),"stress unmount");
#else
 #ifdef BUFFERED_MOUNT_SYNC
 ck(!mount("/dev/vda","/mnt","rustntfs",MS_SYNCHRONOUS,OPT),"synchronous mount");
 #else
 mountj(OPT);
 #endif
 int fd=open(A,O_RDWR);ck(fd>=0,"open buffered file");
 // mmap, splice, direct/NOWAIT remain unsupported in journal mode.
 void *m=mmap(NULL,BLK,PROT_READ,MAP_PRIVATE,fd,0);ck(m==MAP_FAILED,"mmap refused");
 unsigned char small[16]={0};struct iovec iov={.iov_base=small,.iov_len=sizeof(small)};
 ck(pwritev2(fd,&iov,1,0,RWF_NOWAIT)<0,"NOWAIT refused");
 int pipes[2];ck(!pipe(pipes),"pipe");loff_t sploff=0;
 ck(splice(fd,&sploff,pipes[1],NULL,16,0)<0,"splice refused");close(pipes[0]);close(pipes[1]);
 int direct=open(A,O_RDWR|O_DIRECT);
 if(direct>=0){void *aligned=NULL;ck(!posix_memalign(&aligned,BLK,BLK),"direct test alignment");
   ck(pread(direct,aligned,BLK,0)<0&&pwrite(direct,aligned,BLK,0)<0,"direct IO refused");free(aligned);close(direct);}

 #if defined(BUFFERED_SCATTER_BEFORE)||defined(BUFFERED_SCATTER_FSYNC)||defined(BUFFERED_SCATTER_LIMIT)||defined(BUFFERED_SCATTER_ERROR)
 int n=12;
 #ifdef BUFFERED_SCATTER_LIMIT
 n=33;
 #endif
 for(int i=0;i<n;i++)write_pattern(fd,20+i,(size_t)((i*17)%61)*BLK,BLK);
 #ifdef BUFFERED_SCATTER_FSYNC
 ck(!fsync(fd),"scatter fsync");
 #elif defined(BUFFERED_SCATTER_ERROR)
 ck(fsync(fd)<0&&errno==EIO,"scatter discontiguous batch error");
 ck(syncfs(fd)<0&&errno==EIO,"scatter error latch");
 #endif
 cut();
 #elif defined(BUFFERED_TAIL)
 write_pattern(fd,4,LEN-13,13);
 write_pattern(fd,5,LEN-7,7);
 ck(!fsync(fd),"tail fsync");cut();
 #elif defined(BUFFERED_LIMIT)
 for(int i=0;i<33;i++)write_pattern(fd,6+i,(size_t)i*BLK,BLK);
 cut();
 #elif defined(BUFFERED_STAGE_READ_FAIL)
 write_pattern(fd,7,0,BLK);
 unsigned char partial[17]={0};
 ck(pwrite(fd,partial,sizeof(partial),2*BLK+123)<0&&errno==EIO,"new stage RMW read error returned synchronously");
 ck(!fsync(fd),"earlier accepted pending window still commits");cut();
 #else
 stage(fd);
 #if defined(BUFFERED_BEFORE)
 cut();
 #elif defined(BUFFERED_CLOSE)
 close(fd);cut();
 #elif defined(BUFFERED_MOUNT_SYNC)
 cut();
 #elif defined(BUFFERED_RWF_DSYNC)
 unsigned char extra[1024];for(size_t j=0;j<sizeof(extra);j++)extra[j]=(j*19+3*37+73)%251;
 struct iovec vec={.iov_base=extra,.iov_len=sizeof(extra)};
 ck(pwritev2(fd,&vec,1,20000,RWF_DSYNC)==sizeof(extra),"RWF_DSYNC durable write");cut();
 #elif defined(BUFFERED_READ)
 expected_stage();verify(fd);cut();
 #elif defined(BUFFERED_META_REFUSE)
 ck(open("/mnt/no-create",O_CREAT|O_EXCL|O_RDWR,0644)<0,"create refused");
 ck(mkdir("/mnt/no-dir",0755)<0,"mkdir refused");
 ck(ftruncate(fd,LEN-1)<0,"truncate refused");
 ck(rename(A,"/mnt/no-rename")<0,"rename refused");
 ck(unlink(A)<0,"unlink refused");cut();
 #elif defined(BUFFERED_FLUSH_FAIL)
 /* A blkdebug flush error is armed by the first target write. Reading
  * must submit/wait data without triggering any durability flush. */
 expected_stage();verify(fd);
 ck(fsync(fd)<0&&errno==EIO,"explicit fsync reached injected hardware flush error");
 ck(syncfs(fd)<0&&errno==EIO,"syncfs reports raw buffer failure");
 ck(pwrite(fd,small,sizeof(small),4*BLK)<0&&errno==EIO,"write failure latched");
 ck(pread(fd,small,sizeof(small),0)<0&&errno==EIO,"read failure latched");cut();
 #elif defined(BUFFERED_FSYNC)
 ck(!fsync(fd),"fsync committed deferred window");cut();
 #elif defined(BUFFERED_SYNCFS)
 int other=open(B,O_RDONLY);ck(other>=0&&!syncfs(other),"syncfs other inode commits mount window");close(other);cut();
 #elif defined(BUFFERED_ODSYNC)
 int durable=open(A,O_RDWR|O_DSYNC);ck(durable>=0,"O_DSYNC open");
 write_pattern(durable,3,20000,1024);close(durable);cut();
 #elif defined(BUFFERED_OTHER)
 int other=open(B,O_RDWR);ck(other>=0,"open another file");stage(other);cut();
 #elif defined(BUFFERED_UNMOUNT)
 close(fd);ck(!umount("/mnt"),"unmount commits dirty window");
 #elif defined(BUFFERED_WRITE_FAIL)
 ck(fsync(fd)<0&&errno==EIO,"deferred fsync reports actual I/O error");
 ck(pwrite(fd,small,sizeof(small),4*BLK)<0&&errno==EIO,"further writes latched");
 ck(pread(fd,small,sizeof(small),0)<0&&errno==EIO,"reads latched");
 ck(syncfs(fd)<0&&errno==EIO,"syncfs reports mount failure");cut();
 #else
 #error deferred mode required
 #endif
 #endif
#endif
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust without busy inode refs");
 stop(1);
}
