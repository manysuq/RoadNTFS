/* SPDX-License-Identifier: GPL-2.0-only */
/* Creates complex fixtures using the independent in-tree NTFS3 driver only
 * in a disposable QEMU guest. Invoking this binary outside PID 1 is refused. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/falloc.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int ok) { printf("FIXTURE_PREP=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void die(const char *msg) { perror(msg);stop(0); }
static void create_dir(const char *p){if(mkdir(p,0755))die(p);}
static int open_file(const char *p){int fd=open(p,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0644);if(fd<0)die(p);return fd;}
static void all_write(int fd,const void *b,size_t n){const char *p=b;while(n){ssize_t k=write(fd,p,n);if(k<=0)die("write");p+=k;n-=k;}}
static void text_file(const char *path,const char *s){int fd=open_file(path);all_write(fd,s,strlen(s));if(close(fd))die("close");}
static void sync_fd(int fd){if(fsync(fd))die("fsync");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 int module=open("/ntfs3.ko",O_RDONLY);if(module<0||syscall(SYS_finit_module,module,"",0))die("load ntfs3");close(module);
 if(mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"))die("native ntfs3 mount");
 create_dir("/mnt/docs");create_dir("/mnt/docs/子目录");create_dir("/mnt/wide");
 text_file("/mnt/docs/MiXeD.txt","Case insensitive lookup from NTFS UpCase\n");
 text_file("/mnt/docs/Grüße.txt","Unicode name and data\n");
 text_file("/mnt/docs/子目录/данные.txt","Nested Unicode directories\n");
 for(int i=0;i<180;i++){char path[80],payload[48];snprintf(path,sizeof(path),"/mnt/wide/entry-%03d-long-name.txt",i);snprintf(payload,sizeof(payload),"Indexed directory record %03d\n",i);text_file(path,payload);}
 unsigned char block[65536];
 int bench=open_file("/mnt/bench.bin");
 for(unsigned i=0;i<1024;i++){for(size_t j=0;j<sizeof(block);j++)block[j]=(i*11+j*37)%251;all_write(bench,block,sizeof(block));}
 sync_fd(bench);close(bench);
 int frag=open_file("/mnt/fragment.bin"),fill=open_file("/mnt/interleave.bin");
 for(unsigned i=0;i<96;i++){
  for(size_t j=0;j<4096;j++)block[j]=(i*17+j*31)%251;
  all_write(frag,block,4096);sync_fd(frag);
  memset(block,i,sizeof(block));all_write(fill,block,sizeof(block));sync_fd(fill);
 }
 close(frag);close(fill);
 int sparse=open_file("/mnt/sparse.bin");
 const off_t size=8*1024*1024;
 if(ftruncate(sparse,size))die("ftruncate sparse");
 if(pwrite(sparse,"first-island",12,0)!=12||pwrite(sparse,"last-island",11,size-11)!=11)die("sparse islands");
 sync_fd(sparse);
 // A native driver may allocate zeros instead; request a real hole as well.
 if(fallocate(sparse,FALLOC_FL_PUNCH_HOLE|FALLOC_FL_KEEP_SIZE,65536,size-131072))
   printf("PUNCH_HOLE unsupported: %s\n",strerror(errno));
 sync_fd(sparse);
 struct stat st;if(fstat(sparse,&st))die("sparse stat");
 printf("Sparse candidate: size=%lld allocated=%lld\n",(long long)st.st_size,(long long)st.st_blocks*512);
 close(sparse);
 sync();if(umount("/mnt"))die("umount");puts("Native NTFS3 prepared complex image");
 stop(1);
}
