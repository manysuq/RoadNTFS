/* SPDX-License-Identifier: GPL-2.0-only */
/* Inject no faults: drive pwrite/fsync on existing regular file, two ordinary
 * writer sessions; retain reader and reopen with no dirty writes. */
#include <sys/stat.h>
static unsigned long long ticks(struct timespec t){return ((unsigned long long)t.tv_sec+11644473600ULL)*10000000ULL+t.tv_nsec/100;}
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","typed_delay_ms=60000 joint_auto=1");const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"buffers");
 int in=open("/expected-0",O_RDONLY);ck(in>=0&&read(in,expected,n)==(ssize_t)n,"target seed");close(in);
 const unsigned ops[][2]={EVENTS};unsigned long long previous=0;
 for(unsigned m=0;m<4;m++){
  struct io before=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"joint mount");
  int fd=open("/mnt/stream.bin",O_RDWR|O_DSYNC),rr=open("/mnt/stream.bin",O_RDONLY);ck(fd>=0&&rr>=0,"target");struct stat st;
  ck(!fstat(rr,&st),"cold fstat");if(previous)ck(previous==ticks(st.st_mtim)&&previous==ticks(st.st_ctim),"cold SI");
  ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"cold full file");
  if(m==0||m==2)for(unsigned e=m?3:0;e<(m?8U:3U);e++){
   unsigned off=ops[e][0],len=ops[e][1];struct timespec rt={(time_t)1798050000-600*(time_t)e,123456700};ck(!clock_settime(CLOCK_REALTIME,&rt),"guest clock");
   for(unsigned p=off;p<off+len;p++)expected[p]=(unsigned char)((e+1)*31+(p/B)*13+(p%B)*7);
   ck(pwrite(fd,expected+off,len,off)==(ssize_t)len,"pwrite");ck(!fstat(rr,&st),"stat before fsync");unsigned long long now=ticks(st.st_mtim);
   ck(now==ticks(st.st_ctim)&&(!previous||now<previous),"native ordering");ck(!fsync(fd),"fsync");ck(!fstat(rr,&st)&&now==ticks(st.st_mtim)&&now==ticks(st.st_ctim),"stat after fsync");
   ck(!posix_fadvise(rr,0,0,POSIX_FADV_DONTNEED),"drop read pages");ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"refault after completed fsync");
   previous=now;printf("JOINT_TIME_ACK e=%u ticks=%llu\n",e+1,now);
  }
  ck(!close(rr)&&!close(fd)&&!umount("/mnt"),"ordinary drain");if(m%2)ck(before.wr==used().wr,"cold no writes");
 }puts("JOINT_TIME_ALL_PASS");stop(1);return 0;
}
