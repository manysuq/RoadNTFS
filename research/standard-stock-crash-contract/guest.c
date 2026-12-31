/* SPDX-License-Identifier: GPL-2.0-only
 * Stock ntfs3 block-stream and crash oracle, synthetic 128MiB QEMU disk only.
 * No force mount, no writes from inspector, no native Road module.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <linux/fs.h>
#include <unistd.h>
#define B 4096u
#define FULL (1u<<20)
#define CAP (2u<<20)
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static unsigned char buf[8192];
static void stop(int ok){printf("STOCK_CRASH_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("STOCK_CRASH_FAILURE %s errno=%d\n",s,errno);stop(0);}}
static int flag(const char*p){return access(p,F_OK)==0;}
static void module(const char*p){int f=open(p,O_RDONLY);ck(f>=0,p);ck(!syscall(SYS_finit_module,f,"",0)&&!close(f),p);}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v)&&!close(f),p);}
struct io{unsigned long long rd,wr,fl;};
static struct io used(void){
 FILE*f=fopen("/proc/diskstats","r");char l[512],nm[48];unsigned ma,mi;unsigned long long v[17];ck(f!=NULL,"diskstats");
 while(fgets(l,sizeof(l),f)){int n=sscanf(l,"%u %u %47s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
 &ma,&mi,nm,v,v+1,v+2,v+3,v+4,v+5,v+6,v+7,v+8,v+9,v+10,v+11,v+12,v+13,v+14,v+15,v+16);
 if(n==20&&!strcmp(nm,"vda")){fclose(f);return(struct io){v[2],v[6],v[15]};}}
 fclose(f);ck(0,"no whole virtio stats");return(struct io){0};
}
static void delta(const char*tag,struct io base){
 struct io a=used();printf("%s read=%llu write=%llu flush=%llu\n",tag,a.rd-base.rd,a.wr-base.wr,a.fl-base.fl);
}
static void check_queue(void){
 ck(!mkdir("/sys",0700)||errno==EEXIST,"sys dir");ck(!mount("sysfs","/sys","sysfs",MS_RDONLY,NULL),"sysfs");
 char x[64];int f=open("/sys/block/vda/queue/fua",O_RDONLY);ck(f>=0,"query virtio fua");
 ssize_t n=read(f,x,sizeof(x));ck(n==2&&x[0]=='0'&&x[1]=='\n'&&!close(f),"no native FUA (logger cannot represent it)");
 f=open("/sys/block/vda/queue/write_cache",O_RDONLY);ck(f>=0,"query cache");n=read(f,x,sizeof(x));
 ck(n==11&&!memcmp(x,"write back\n",11)&&!close(f),"writeback cache with flush");
 ck(!umount("/sys"),"sysfs unmount");puts("STOCK_CRASH_QUEUE fua=0 writeback=1");
}
static void inspect(const char*name){
 char path[128];int n=snprintf(path,sizeof(path),"/mnt/%s",name);ck(n>0&&n<(int)sizeof(path),"inspect path");
 int f=open(path,O_RDONLY);if(f<0){printf("STOCK_CRASH_FILE %s state=absent_or_error errno=%d\n",name,errno);return;}
 struct stat st;if(fstat(f,&st)||!S_ISREG(st.st_mode)||st.st_size<0||st.st_size>CAP){printf("STOCK_CRASH_FILE %s state=invalid_stat errno=%d\n",name,errno);close(f);return;}
 uint64_t hash=UINT64_C(14695981039346656037);size_t total=0;ssize_t got;
 while((got=read(f,buf,sizeof(buf)))>0){
  if(total+(size_t)got>CAP){printf("STOCK_CRASH_FILE %s state=oversize\n",name);close(f);return;}
  for(ssize_t i=0;i<got;i++){hash^=buf[i];hash*=UINT64_C(1099511628211);}total+=(size_t)got;
 }
 int saved=errno,closed=close(f);
 if(got<0||total!=(size_t)st.st_size||closed){printf("STOCK_CRASH_FILE %s state=read_error errno=%d\n",name,got<0?saved:errno);return;}
 printf("STOCK_CRASH_FILE %s state=ok size=%zu fnv=%016"PRIx64"\n",name,total,hash);
}
static void inspect_all(void){
 const char*names[]={"stream.bin","sentinel.bin","old.bin","fresh.bin","renamed.bin"};
 for(unsigned i=0;i<5;i++)inspect(names[i]);
}
static void bytes(unsigned char base,unsigned n){ck(n<=sizeof(buf),"buffer size");for(unsigned i=0;i<n;i++)buf[i]=(unsigned char)(base+i*17u);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int inspect_ro=flag("/inspect-ro"),inspect_rw=flag("/inspect-rw"),cut=flag("/cut"),
     overwrite=flag("/overwrite"),create=flag("/create"),rename_mode=flag("/rename"),grow=flag("/grow"),unlink_mode=flag("/unlink");
 ck(inspect_ro+inspect_rw+overwrite+create+rename_mode+grow+unlink_mode==1,"one mode");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int dev=open("/dev/vda",O_RDONLY),ro=-1;ck(dev>=0&&!ioctl(dev,BLKROGET,&ro)&&ro==inspect_ro&&!close(dev),"whole synthetic device mode");
 module("/nls_utf8.ko");module("/ntfs3.ko");if(!inspect_ro&&!inspect_rw)check_queue();
 struct io boot=used();
 int rc=mount("/dev/vda","/mnt","ntfs3",FLAGS|(inspect_ro?MS_RDONLY:0),"iocharset=utf8");
 if(inspect_ro||inspect_rw){
  if(rc){printf("STOCK_CRASH_INSPECT mounted=0 readonly=%d errno=%d\n",inspect_ro,errno);delta("STOCK_CRASH_INSPECT_IO",boot);stop(1);}
  printf("STOCK_CRASH_INSPECT mounted=1 readonly=%d errno=0\n",inspect_ro);inspect_all();
  if(umount("/mnt")){printf("STOCK_CRASH_UNMOUNT_ERROR errno=%d\n",errno);delta("STOCK_CRASH_INSPECT_IO",boot);stop(1);}
  delta("STOCK_CRASH_INSPECT_IO",boot);stop(1);
 }
 ck(!rc,"normal stock mount");
 struct io before=used();delta("STOCK_CRASH_MOUNT_IO",boot);
 if(overwrite){
  int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"open existing stream");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL,"exact initial stream");
  unsigned pages[]={0,7,100,255};
  for(unsigned i=0;i<4;i++){bytes((unsigned char)(0x40+i),B);ck(pwrite(f,buf,B,(off_t)pages[i]*B)==B,"ordinary overwrite");}
  ck(!fsync(f)&&!close(f),"confirmed file fsync");
 }else if(grow){
  int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"open existing stream");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL,"initial size");
  bytes(0x71,B);ck(pwrite(f,buf,B,FULL+B)==B,"extend across 4KiB zero gap");
  ck(!fsync(f)&&!close(f),"confirmed grow fsync");
 }else{
  int dir=open("/mnt",O_RDONLY|O_DIRECTORY);ck(dir>=0,"parent dir");
  if(create){
   int f=openat(dir,"fresh.bin",O_WRONLY|O_CREAT|O_EXCL,0644);ck(f>=0,"new file");
   bytes(0x53,sizeof(buf));ck(write(f,buf,sizeof(buf))==(ssize_t)sizeof(buf),"new file DATA");ck(!fsync(f)&&!close(f),"file fsync before directory");
  }else if(rename_mode)ck(!renameat(dir,"old.bin",dir,"renamed.bin"),"rename");
  else if(unlink_mode)ck(!unlinkat(dir,"old.bin",0),"unlink");
  ck(!fsync(dir)&&!close(dir),"confirmed directory fsync");
 }
 delta("STOCK_CRASH_ACK_IO",before);delta("STOCK_CRASH_ACK_TOTAL",boot);puts("STOCK_CRASH_ACK=PASS");
 if(cut){puts("STOCK_CRASH_CUT_READY");for(;;)pause();}
 ck(!umount("/mnt"),"ordinary drain");delta("STOCK_CRASH_FINAL_IO",boot);stop(1);return 0;
}
