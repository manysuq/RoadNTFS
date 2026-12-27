/* Compile after ordinary guest console/disk accounting helpers. */
#include <sys/stat.h>
#include <sys/klog.h>
#define CALLS 128
#define WIDTH (128*1024)
static unsigned char in[CALLS][WIDTH];
static char msgs[1<<20];
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int stock=access("/nls_utf8.ko",F_OK)==0;
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}else module("/rust_ntfs.ko","typed_delay_ms=60000");
 for(unsigned e=0;e<CALLS;e++)for(unsigned i=0;i<WIDTH;i++)in[e][i]=(unsigned char)(e*61+i/B*37+i%B*11);
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 struct io boot=used();uint64_t begin=ns();ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"experimental_overwrite"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct io pre=used();uint64_t start=ns(),sy[CALLS/8],pw[CALLS],last=start;
 for(unsigned e=0;e<CALLS;e++){
  uint64_t a=ns();ck(pwrite(f,in[e],WIDTH,(off_t)e*WIDTH)==WIDTH,"128KiB pwrite");uint64_t b=ns();pw[e]=b-a;
  if((e&7)==7){ck(!fsync(f),"fsync");last=ns();sy[e/8]=last-b;}
 }
 struct stat st;ck(!fstat(f,&st),"final live stamps");ck(!close(f)&&!umount("/mnt"),"drain");uint64_t end=ns();struct io z=used();
 printf("STREAM_RESULT warm_ns=%llu cold_ns=%llu drain_ns=%llu mount_read_sectors=%llu read_sectors=%llu write_sectors=%llu flush=%llu\n",(unsigned long long)(end-start),(unsigned long long)(end-begin),(unsigned long long)(end-last),pre.rd-boot.rd,z.rd-pre.rd,z.wr-pre.wr,z.fl-pre.fl);
 printf("LIVE_SI %lld %lu %lld %lu\n",(long long)st.st_mtim.tv_sec,(unsigned long)st.st_mtim.tv_nsec,(long long)st.st_ctim.tv_sec,(unsigned long)st.st_ctim.tv_nsec);
 for(unsigned e=0;e<CALLS;e++)printf("PW %u %llu\n",e,(unsigned long long)pw[e]);
 for(unsigned e=0;e<CALLS/8;e++)printf("FS %u %llu\n",e,(unsigned long long)sy[e]);
 if(!stock){
  int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"log");msgs[nr]=0;char *str=msgs;
  while((str=strstr(str,"RANGE_DATA pages="))!=NULL){unsigned n=0;ck(sscanf(str,"RANGE_DATA pages=%u",&n)==1,"actual selected size");printf("WB %u\n",n);str++;}
 }
 stop(1);return 0;
}
