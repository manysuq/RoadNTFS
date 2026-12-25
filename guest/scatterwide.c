/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual bounded large raw scatter tests, on synthetic throwaway guest disks. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define LEN (1024*B)
#define STR1(x) #x
#define STR(x) STR1(x)
#define OPTIONS "experimental_buffered_data,experimental_buffered_slots=" STR(SW_SLOTS)
#define PATH1 "/mnt/bench.bin"
#define PATH2 "/mnt/other.bin"
static unsigned char buf[B];
static void stop(int good){printf("SW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("SW_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static unsigned __attribute__((unused)) logical(unsigned i){return (i*37+7)%1024;}
static void __attribute__((unused)) pattern(unsigned char *p,unsigned phase,size_t n){for(size_t i=0;i<n;i++)p[i]=(i*19+phase*37+5)%251;}
static void __attribute__((unused)) stage(int fd,unsigned count){for(unsigned i=0;i<count;i++){pattern(buf,11+i,B);if(pwrite(fd,buf,B,(off_t)logical(i)*B)!=B)stop(0);}printf("PASS: accepted %u distinct allocated slots\n",count);}
static unsigned __attribute__((unused)) rmw_pair(void){unsigned used[1024]={0};for(unsigned i=0;i<SW_SLOTS-1;i++)used[logical(i)]=1;for(unsigned i=0;i<SW_SLOTS-1;i++){unsigned b=logical(i);if(b<1023&&!used[b+1])return b;}stop(0);return 0;}
static unsigned __attribute__((unused)) overflow_triple(void){unsigned used[1024]={0};for(unsigned i=0;i<SW_SLOTS-1;i++)used[logical(i)]=1;for(unsigned i=0;i<SW_SLOTS-1;i++){unsigned b=logical(i);if(b<1022&&!used[b+1]&&!used[b+2])return b;}stop(0);return 0;}
static uint64_t __attribute__((unused)) fnv(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0,"native read open");struct stat st;ck(!fstat(fd,&st)&&st.st_size==LEN,"native exact length");uint64_t h=14695981039346656037ULL;for(unsigned i=0;i<1024;i++){if(read(fd,buf,B)!=B)stop(0);for(unsigned j=0;j<B;j++){h^=buf[j];h*=1099511628211ULL;}}ck(read(fd,buf,1)==0,"native EOF");close(fd);return h;}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef SW_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native RO");
 printf("SW_NATIVE first=%016llx second=%016llx\n",(unsigned long long)fnv(PATH1),(unsigned long long)fnv(PATH2));ck(!umount("/mnt"),"native unmount");stop(1);
#elif defined(SW_MODE)
 module("/rust_ntfs.ko");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_buffered_data,experimental_buffered_slots=63")<0&&errno==EINVAL,"invalid capacity refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite,experimental_buffered_slots=64")<0&&errno==EOPNOTSUPP,"slots without raw mode refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_buffered_slots=64")<0&&errno==EOPNOTSUPP,"slots never affect strict journal");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"explicit expanded mode");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_buffered_data")<0&&errno==EBUSY,"different capacity cannot share");
 ck(!mount("/dev/vda","/mnt2","rustntfs",0,OPTIONS),"equal explicit capacity shares");ck(!umount("/mnt2"),"shared unmount");
 ck(mount(NULL,"/mnt","rustntfs",MS_REMOUNT,"experimental_buffered_slots=32")<0&&errno==EOPNOTSUPP,"live capacity change refused");
 ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"clean unload");stop(1);
#elif defined(SW_FRAGMENT)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"expanded fragmented mount");
 int fd=open("/mnt/fragment.bin",O_RDWR);ck(fd>=0,"plain fragmented file");
 for(unsigned i=0;i<96;i++){pattern(buf,260+i,B);if(pwrite(fd,buf,B,(off_t)((i*37+7)%96)*B)!=B)stop(0);}
 ck(!fsync(fd),"96 discontiguous logical/physical slots durable");cut();
#elif defined(SW_SPARSE_BEFORE)||defined(SW_SPARSE_FSYNC)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"expanded raw sparse mount");
 int fd=open("/mnt/sparse.bin",O_RDWR);ck(fd>=0,"true allocated islands");
 pattern(buf,241,37);ck(pwrite(fd,buf,37,13)==37,"first allocated island");
 pattern(buf,242,19);ck(pwrite(fd,buf,19,1024*1024+7)==19,"second allocated island 1 MiB away");
 ck(pwrite(fd,buf,B,4096)<0&&errno==EOPNOTSUPP,"hole modification refused");
 ck(pwrite(fd,buf,20,4090)<0&&errno==EOPNOTSUPP,"cross-hole request refused");
 #ifdef SW_SPARSE_FSYNC
 ck(!fsync(fd),"both distant allocated islands durable");ck(pread(fd,buf,B,4096)==B,"hole readable");for(size_t i=0;i<B;i++)if(buf[i])stop(0);
 #endif
 cut();
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"explicit expanded raw mount");
 int fd=open(PATH1,O_RDWR);ck(fd>=0,"open allocated data");
 #if defined(SW_BEFORE)
 stage(fd,SW_SLOTS);
 #elif defined(SW_OVERFLOW)
 stage(fd,SW_SLOTS+1);
 #elif defined(SW_OVERFLOW_MULTI)
 stage(fd,SW_SLOTS-1);unsigned b=overflow_triple();static unsigned char three[3*B];pattern(three,250,sizeof(three));ck(pwrite(fd,three,sizeof(three),(off_t)b*B)==sizeof(three),"multi-block request overlaps active slot and overflows capacity");
 #elif defined(SW_FSYNC)
 stage(fd,SW_SLOTS+1);pattern(buf,230,257);ck(pwrite(fd,buf,257,(off_t)logical(0)*B+123)==257,"old-window partial overwrite after capacity drain");ck(!fsync(fd),"expanded explicit fsync");
 #elif defined(SW_RMW_FAIL)
 stage(fd,SW_SLOTS-1);unsigned b=rmw_pair();pattern(buf,237,34);ck(pwrite(fd,buf,34,(off_t)(b+1)*B-17)<0&&errno==EIO,"new slot RMW failure refuses entire request");ck(!fsync(fd),"prior intact pending slots durable");
 #elif defined(SW_WRITE_FAIL)
 stage(fd,SW_SLOTS);ck(fsync(fd)<0&&errno==EIO,"large raw physical batch has actual target EIO");ck(syncfs(fd)<0&&errno==EIO,"syncfs error latch");ck(pread(fd,buf,1,0)<0&&errno==EIO,"read latch");ck(pwrite(fd,buf,1,0)<0&&errno==EIO,"write latch");
 #elif defined(SW_FLUSH_FAIL)
 stage(fd,SW_SLOTS);unsigned char expect[B];pattern(expect,11,B);ck(pread(fd,buf,B,(off_t)logical(0)*B)==B&&!memcmp(buf,expect,B),"read drains all and sees own data");ck(fsync(fd)<0&&errno==EIO,"explicit hardware flush EIO");ck(syncfs(fd)<0&&errno==EIO,"flush error latched");
 #elif defined(SW_OTHER)
 stage(fd,SW_SLOTS);int other=open(PATH2,O_RDWR);ck(other>=0,"second inode");pattern(buf,240,37);ck(pwrite(other,buf,37,13)==37,"different inode drains full old window");ck(!syncfs(other),"syncfs makes both windows durable");close(other);
 #else
 #error scenario required
 #endif
 cut();
#endif
 return 125;
}
