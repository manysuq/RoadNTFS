/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual write-through experiment. PID 1 exclusively in a disposable guest. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#define BLK 4096
#define BATCH (128*1024)
#define BENCHSIZE (64UL*1024*1024)
static unsigned char data[BATCH], checkbuf[BATCH];
static void stop(int ok) { printf("RW_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void die(const char *msg) { perror(msg); stop(0); }
static void check(int ok,const char *label) { if(!ok){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);} printf("PASS: %s\n",label); }
static void load(const char *path){int fd=open(path,O_RDONLY);if(fd<0||syscall(SYS_finit_module,fd,"",0))die(path);close(fd);}
static void flush(int fd){if(fsync(fd))die("fsync");}
static void fill(unsigned seed,size_t len){for(size_t i=0;i<len;i++)data[i]=(seed+i*17+(i>>7))%251;}
static void overwrite(int fd,off_t pos,size_t len,unsigned seed){
 fill(seed,len);
 if(pwrite(fd,data,len,pos)!=(ssize_t)len)die("pwrite");
 memset(checkbuf,0,sizeof(checkbuf));
 if(pread(fd,checkbuf,len,pos)!=(ssize_t)len||memcmp(data,checkbuf,len))die("read after overwrite");
}
static int open_rw(const char *path){int fd=open(path,O_RDWR|O_DSYNC);if(fd<0)die(path);return fd;}
static void command(char *const argv[]){pid_t p=fork();if(p<0)die("fork");if(!p){execv(argv[0],argv);_exit(127);}int status;if(waitpid(p,&status,0)<0||!WIFEXITED(status)||WEXITSTATUS(status))die(argv[0]);}
static void hashes(const char *root){
 char a[128],b[128];snprintf(a,sizeof(a),"%s/bench.bin",root);snprintf(b,sizeof(b),"%s/fragment.bin",root);
 char *args[]={"/usr/bin/sha256sum",a,b,NULL};command(args);
}
static double now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))die("clock");return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static void bench(int fd,const char *driver,int rep,int random){
 uint32_t rng=0x5ca1ab1eU;
 size_t count=random?128:32,len=random?BLK:BATCH;
 double start=now();
 for(size_t i=0;i<count;i++){
  rng=rng*1664525U+1013904223U;
  off_t pos=random?(off_t)(rng%16384)*BLK:8*1024*1024+(off_t)i*BATCH;
  fill((unsigned)(rep*43+i*7),len);
  if(pwrite(fd,data,len,pos)!=(ssize_t)len)die("benchmark pwrite");
  // O_DSYNC on both drivers; the prototype always flushes every write.
 }
 flush(fd);
 printf("WRITE_BENCH driver=%s workload=%s rep=%d ms=%.3f bytes=%zu\n",driver,random?"rand4Kx128":"seq128Kx32",rep,now()-start,count*len);
}
static void initial(const char *root,int is_rust){
 char path[128]; snprintf(path,sizeof(path),"%s/bench.bin",root);
 int fd=open_rw(path);
 check(pread(fd,checkbuf,BLK,0)==BLK&&checkbuf[33]==(33*37)%251,"warm existing page before write");
 unsigned char *map=mmap(NULL,BLK,PROT_READ,MAP_PRIVATE,fd,0);
 check(map!=MAP_FAILED&&map[17]==(17*37)%251,"warm private mmap");
 if(is_rust){
  memset(data,0xea,sizeof(data));
  check(pwrite(fd,data,BATCH,1)<0&&errno==EINVAL,"unaligned >128KiB effective span refused");
  check(pwrite(fd,data,10,BENCHSIZE-5)<0&&errno==EOPNOTSUPP,"partial cross-EOF refused");
  void *bad=mmap(NULL,BLK,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
  check(bad!=MAP_FAILED,"inaccessible user buffer mapped");
  check(pwrite(fd,bad,BLK,0)<0&&errno==EFAULT,"copy fault refuses write");
  munmap(bad,BLK);
  check(pwrite(fd,data,BLK,BENCHSIZE)<0&&errno==EOPNOTSUPP,"extension refused");
  check(pwrite(fd,data,BATCH,BENCHSIZE-BLK)<0&&errno==EOPNOTSUPP,"cross-EOF whole request refused");
  check(ftruncate(fd,BENCHSIZE+BLK)<0,"truncate/resize refused");
  check(ftruncate(fd,BENCHSIZE-BLK)<0,"shrink refused");
  check(fchmod(fd,0600)<0,"metadata chmod refused");
  int a=open(path,O_WRONLY|O_APPEND);check(a>=0,"open append");
  check(write(a,data,BLK)<0&&errno==EOPNOTSUPP,"append refused");close(a);
  a=open(path,O_WRONLY|O_TRUNC);check(a<0,"O_TRUNC refused");
  void *w=mmap(NULL,BLK,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
  check(w==MAP_FAILED,"shared writable mmap refused");
  check(pread(fd,checkbuf,BLK,0)==BLK&&checkbuf[33]==(33*37)%251,"all refused writes preserved initial bytes");
 }
 overwrite(fd,0,BLK,71);
 fill(71,BLK);
 check(!memcmp(map,data,BLK),"private read mapping sees updated clean page");
 unsigned char snapshot[37];memcpy(snapshot,map+100,sizeof(snapshot));
 check(pwrite(fd,map+100,sizeof(snapshot),2*BLK+3)==sizeof(snapshot),"mmap source copied before cache invalidation");
 check(pread(fd,checkbuf,sizeof(snapshot),2*BLK+3)==sizeof(snapshot)&&!memcmp(snapshot,checkbuf,sizeof(snapshot)),"mmap-source data verified");
 munmap(map,BLK);
 overwrite(fd,BLK-7,21,77);
 overwrite(fd,3*BLK+123,37,119);
 overwrite(fd,1024*1024,BATCH,99);
 overwrite(fd,BENCHSIZE-BLK,BLK,241);
 overwrite(fd,BENCHSIZE-19,19,157);
 flush(fd);close(fd);
 fd=open(path,O_RDONLY);check(fd>=0,"reopen overwritten file");
 fill(99,BATCH);check(pread(fd,checkbuf,BATCH,1024*1024)==BATCH&&!memcmp(data,checkbuf,BATCH),"reopen reads exact payload");
 struct stat st;check(!fstat(fd,&st)&&st.st_size==BENCHSIZE,"file length preserved");close(fd);
 snprintf(path,sizeof(path),"%s/fragment.bin",root);fd=open_rw(path);
 for(unsigned i=0;i<3;i++)overwrite(fd,(off_t)i*BATCH,BATCH,201+i*13);
 flush(fd);close(fd);
 if(is_rust){
  snprintf(path,sizeof(path),"%s/docs/MiXeD.txt",root);fd=open(path,O_WRONLY);
  check(fd>=0,"open resident file");
  check(pwrite(fd,data,BLK,0)<0,"resident/size-changing write refused");close(fd);
  snprintf(path,sizeof(path),"%s/should-not-exist",root);fd=open(path,O_WRONLY|O_CREAT,0600);
  check(fd<0,"create refused");check(access(path,F_OK)<0,"create left no entry");
  snprintf(path,sizeof(path),"%s/fragment.bin",root);check(unlink(path)<0,"unlink refused");
 }
}
struct worker { const char *path; unsigned id; };
static void *concurrent_writer(void *opaque){
 const struct worker *w=opaque;
 int fd=open(w->path,O_RDWR|O_DSYNC);
 if(fd<0)return (void*)1;
 unsigned char a[37],b[37];
 for(unsigned i=0;i<32;i++){
  unsigned seed=93+w->id*29+i*3;
  for(size_t j=0;j<sizeof(a);j++)a[j]=(seed+j*17+(j>>7))%251;
  off_t pos=24*1024*1024+(off_t)w->id*BATCH+(off_t)i*BLK+13;
  if(pwrite(fd,a,sizeof(a),pos)!=sizeof(a)||pread(fd,b,sizeof(b),pos)!=sizeof(b)||memcmp(a,b,sizeof(a))){
   close(fd);return (void*)1;
  }
 }
 if(fsync(fd)){close(fd);return (void*)1;}
 close(fd);return NULL;
}
static void concurrent(const char *path){
 struct worker a={path,0},b={path,1};
 pthread_t t1,t2;void *r1,*r2;
 check(!pthread_create(&t1,NULL,concurrent_writer,&a),"start concurrent writer 1");
 check(!pthread_create(&t2,NULL,concurrent_writer,&b),"start concurrent writer 2");
 check(!pthread_join(t1,&r1)&&!pthread_join(t2,&r2)&&!r1&&!r2,"64 concurrent byte writes and immediate reads verified");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/rust",0755);mkdir("/native",0755);mkdir("/sparse",0755);mkdir("/tail",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 load("/rust_ntfs.ko");load("/ntfs3.ko");
 check(mount("/dev/vda","/rust","rustntfs",0,NULL)<0,"RW refused without explicit option");
 if(mount("/dev/vda","/rust","rustntfs",0,"experimental_overwrite"))die("explicit Rust overwrite mount");
 if(mount("/dev/vdb","/native","ntfs3",0,"iocharset=utf8"))die("native RW");
 if(mount("/dev/vdc","/sparse","rustntfs",0,"experimental_overwrite"))die("sparse overwrite mount");
 int sparse=open_rw("/sparse/sparse.bin");fill(151,BLK);
 check(pwrite(sparse,data,BLK,4096)<0&&errno==EOPNOTSUPP,"unallocated sparse hole refused");
 check(pwrite(sparse,data,20,4090)<0&&errno==EOPNOTSUPP,"cross-hole entire byte request refused");
 check(pread(sparse,checkbuf,BLK,0)==BLK&&checkbuf[0]=='X',"rejected sparse writes unchanged");
 overwrite(sparse,13,37,151);
 overwrite(sparse,1024*1024+7,19,77);
 check(pread(sparse,checkbuf,BLK,4096)==BLK,"sparse hole still readable");
 for(unsigned i=0;i<BLK;i++)if(checkbuf[i])die("sparse hole modified");
 flush(sparse);close(sparse);if(umount("/sparse"))die("umount sparse");
 if(mount("/dev/vdd","/tail","rustntfs",0,"experimental_overwrite"))die("tail overwrite mount");
 int tail=open_rw("/tail/large.bin");
 overwrite(tail,255123-13,13,201);
 struct stat st;check(!fstat(tail,&st)&&st.st_size==255123,"unaligned final-block file size preserved");
 check(pwrite(tail,data,4,255123-2)<0&&errno==EOPNOTSUPP,"final partial cross-EOF refused");
 flush(tail);close(tail);if(umount("/tail"))die("umount tail");
 initial("/rust",1);initial("/native",0);
 int a=open_rw("/rust/bench.bin"), b=open_rw("/native/bench.bin");
 for(int rep=0;rep<3;rep++){
  if(rep%2){bench(b,"ntfs3",rep,0);bench(b,"ntfs3",rep,1);bench(a,"rustntfs",rep,0);bench(a,"rustntfs",rep,1);}
  else{bench(a,"rustntfs",rep,0);bench(a,"rustntfs",rep,1);bench(b,"ntfs3",rep,0);bench(b,"ntfs3",rep,1);}
 }
 close(a);close(b);
 concurrent("/rust/bench.bin");
 concurrent("/native/bench.bin");
 hashes("/rust");hashes("/native");
 if(umount("/rust")||umount("/native"))die("clean RW unmount");
 if(syscall(SYS_delete_module,"rust_ntfs",0)<0)die("unload rust");
 // Independently reopen and read the Rust-written volume via the stock driver.
 if(mount("/dev/vda","/rust","ntfs3",MS_RDONLY,"iocharset=utf8"))die("independent ntfs3 reopen");
 hashes("/rust");
 if(umount("/rust"))die("ntfs3 reopen unmount");
 if(mount("/dev/vdc","/sparse","ntfs3",MS_RDONLY,"iocharset=utf8"))die("native reopen sparse");
 if(mount("/dev/vdd","/tail","ntfs3",MS_RDONLY,"iocharset=utf8"))die("native reopen partial tail");
 char *special[]={"/usr/bin/sha256sum","/sparse/sparse.bin","/tail/large.bin",NULL};command(special);
 if(umount("/sparse")||umount("/tail"))die("native special unmount");
 if(syscall(SYS_delete_module,"ntfs3",0)<0)die("unload ntfs3");
 puts("PASS: independent native remount, clean unload");
 stop(1);
}
