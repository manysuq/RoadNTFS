/* SPDX-License-Identifier: GPL-2.0-only
 * Normal POSIX writeback and overwrite contention, no injected pauses in
 * kernel, no crash, no external device. Compile after range guest helpers. */
#include <pthread.h>
#include <sys/klog.h>
#include <sys/stat.h>
#define REGION 2048u
#define BLOCKS 32u
#define ROUNDS 6u
static unsigned char in[2][REGION*B];
static char msgs[1<<20];
static pthread_barrier_t barrier;
static int fd;
static void meet(void){
 int rc=pthread_barrier_wait(&barrier);ck(!rc||rc==PTHREAD_BARRIER_SERIAL_THREAD,"barrier");
}
static unsigned char value(unsigned tag,unsigned v,unsigned i){
 return (unsigned char)(tag*53+(v&255)*(1+(i&31))+(v>>8)*47+i*11+(i>>8)*23);
}
static void fill(unsigned slot,unsigned tag){
 for(unsigned v=0;v<REGION;v++)for(unsigned i=0;i<B;i++)in[slot][v*B+i]=value(tag,v,i);
}
static void write_all(unsigned slot){
 for(unsigned v=0;v<REGION;v+=BLOCKS)ck(pwrite(fd,in[slot]+v*B,BLOCKS*B,(off_t)v*B)==BLOCKS*B,"concurrent pwrite");
}
static void *writeback(void *arg){
 (void)arg;meet();
 ck(!sync_file_range(fd,0,REGION*B,SYNC_FILE_RANGE_WRITE),"ordinary writeback");
 return NULL;
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 module("/rust_ntfs.ko","typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 borrow_folios=1");
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount");
 fd=open("/mnt/stream.bin",O_RDWR);ck(fd>=0,"target");
 struct io old=used();uint64_t a=ns();
 for(unsigned r=0;r<ROUNDS;r++){
  pthread_t t;fill(0,2*r+1);fill(1,2*r+2);
  write_all(0);
  ck(!pthread_barrier_init(&barrier,NULL,2),"barrier init");
  ck(!pthread_create(&t,NULL,writeback,NULL),"wb thread");
  meet();
  /* Vary only the user thread's scheduling in ordinary operation. */
  static const long delay[]={0,50000,100000,250000,500000,1000000};
  struct timespec sl={0,delay[r]};if(sl.tv_nsec)nanosleep(&sl,NULL);
  write_all(1);
  ck(!pthread_join(t,NULL),"wb join");ck(!pthread_barrier_destroy(&barrier),"barrier destroy");
  ck(!fsync(fd),"normal fsync");
 }
 /* Two short unaligned writes into a previously untouched page.
  * Both fsyncs publish the exact full page including preserved bytes. */
 unsigned char p1[137],p2[211];memset(p1,0x73,sizeof(p1));memset(p2,0xa6,sizeof(p2));
 ck(pwrite(fd,p1,sizeof(p1),(off_t)3000*B+53)==sizeof(p1),"partial one");ck(!fsync(fd),"partial fsync one");
 ck(pwrite(fd,p2,sizeof(p2),(off_t)3000*B+87)==sizeof(p2),"partial two");ck(!fsync(fd),"partial fsync two");
 struct stat st;ck(!fstat(fd,&st),"timestamps");
 ck(!close(fd)&&!umount("/mnt"),"ordinary drain");
 struct io z=used();printf("BORROW_IO warm_ns=%llu wr=%llu flush=%llu\n",(unsigned long long)(ns()-a),z.wr-old.wr,z.fl-old.fl);
 printf("LIVE_SI %lld %lu %lld %lu\n",(long long)st.st_mtim.tv_sec,(unsigned long)st.st_mtim.tv_nsec,(long long)st.st_ctim.tv_sec,(unsigned long)st.st_ctim.tv_nsec);
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 char *p=msgs;while((p=strstr(p,"S_BORROW_RANGE start="))){unsigned long long first;size_t count;
 ck(sscanf(p,"S_BORROW_RANGE start=%llu pages=%zu",&first,&count)==2,"range");printf("BORROW_RANGE %llu %zu\n",first,count);p++;}
 p=strstr(msgs,"S_BORROW_WAIT count=");unsigned long long waits=0;
 ck(p&&sscanf(p,"S_BORROW_WAIT count=%llu",&waits)==1,"wait witness");
 printf("BORROW_WAITS %llu\n",waits);
 stop(1);return 0;
}
