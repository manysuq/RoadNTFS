/* SPDX-License-Identifier: GPL-2.0-only */
#include <pthread.h>
#include <sys/stat.h>
static pthread_barrier_t launch;
struct call{int fd,ok;};
static void *syncer(void *z){struct call *c=z;int n=pthread_barrier_wait(&launch);c->ok=(!n||n==PTHREAD_BARRIER_SERIAL_THREAD)&&!fsync(c->fd);return NULL;}
static uint64_t ticks(struct timespec t){return ((uint64_t)t.tv_sec+11644473600ULL)*10000000ULL+t.tv_nsec/100;}
static void gettimepair(int fd,uint64_t *mt,uint64_t *ct){struct stat x;ck(!fstat(fd,&x),"fstat");*mt=ticks(x.st_mtim);*ct=ticks(x.st_ctim);}
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","7\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 uint64_t start=ns();struct io before=used();
 unsigned prep=access("/prepare",F_OK)==0,more=access("/more",F_OK)==0;
 module("/rust_ntfs.ko","cohort_ms=20 wal_pipeline=1");ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,prep?"experimental_redo_async_init,GEN_FLAGS":"experimental_redo_async,GEN_FLAGS,experimental_redo_buffered_full_page"),"mount");
 if(prep){ck(!umount("/mnt"),"prepared");stop(1);}
 const char *path[]={"/mnt/stream.bin","/mnt/lab-reserved.bin"};struct call c[2];uint64_t stamp[2]={0};
 for(unsigned k=0;k<2;k++){c[k].fd=open(path[k],O_RDWR);ck(c[k].fd>=0,"native writer");}
 ck(!pthread_barrier_init(&launch,NULL,2),"barrier");
 for(unsigned e=more?4:1;e<=(more?6u:3u);e++){
   unsigned char x[16384],y[16384];off_t o=(37+2*(e%2))*4096;
   for(unsigned k=0;k<2;k++){
     struct timespec when={.tv_sec=1900000000-600*(time_t)e-60*(time_t)k,.tv_nsec=0};ck(!clock_settime(CLOCK_REALTIME,&when),"clock");
     for(unsigned j=0;j<sizeof(x);j++)x[j]=(unsigned char)(k*71+e*33+j*7);
     ck(pwrite(c[k].fd,x,sizeof(x),o)==sizeof(x),"pwrite");
     uint64_t m,t;gettimepair(c[k].fd,&m,&t);ck(m==t&&m>=ticks(when)&&m<ticks(when)+30000000ULL,"pwrite immediately visible");stamp[k]=m;
   }
   pthread_t th[2];for(unsigned k=0;k<2;k++){c[k].ok=0;ck(!pthread_create(&th[k],NULL,syncer,c+k),"spawn");}
   for(unsigned k=0;k<2;k++)ck(!pthread_join(th[k],NULL)&&c[k].ok,"sync data and native SI cohort");
   for(unsigned k=0;k<2;k++){uint64_t m,t;gettimepair(c[k].fd,&m,&t);ck(m==stamp[k]&&t==stamp[k],"fsync preserved time");
      ck(!posix_fadvise(c[k].fd,o,sizeof(y),POSIX_FADV_DONTNEED)&&pread(c[k].fd,y,sizeof(y),o)==sizeof(y),"captured readback");
      for(unsigned j=0;j<sizeof(y);j++)ck(y[j]==(unsigned char)(k*71+e*33+j*7),"logical bytes");
      printf("COTIME_ACK e=%u owner=%u ticks=%llu\n",e,k,(unsigned long long)m);}
 }
 for(unsigned k=0;k<2;k++)ck(!close(c[k].fd),"close");ck(!umount("/mnt"),"full final drain");struct io end=used();printf("COTIME_IO elapsed=%llu wr=%llu flush=%llu\n",(unsigned long long)(ns()-start),end.wr-before.wr,end.fl-before.fl);stop(1);return 0;
}
