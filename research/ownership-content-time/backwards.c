#include <sys/stat.h>
/* Positive clock and dirty ordering: no rejection or fault path is tested. */
static void put_stamp(int fd,int rank,int pos,int count,time_t sec){
 struct timespec w={.tv_sec=sec,.tv_nsec=150000000};
 ck(!clock_settime(CLOCK_REALTIME,&w),"guest wall");
 size_t n=(size_t)count*B;unsigned char *p=malloc(n);ck(!!p,"write buffer");
 for(size_t i=0;i<n;i++)p[i]=(unsigned char)(rank*57+(i/B)*29+(i%B)*5);
 ck(pwrite(fd,p,n,(off_t)pos*B)==(ssize_t)n,"write");free(p);
 struct stat st;ck(!fstat(fd,&st),"stat");ck(st.st_mtim.tv_sec==sec&&st.st_ctim.tv_sec==sec&&st.st_mtim.tv_nsec==st.st_ctim.tv_nsec,"live times");
 printf("STAMP_CALL %d %lld %09lu\n",rank,(long long)st.st_mtim.tv_sec,(unsigned long)st.st_mtim.tv_nsec);
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");module("/rust_ntfs.ko","typed_delay_ms=60000");
 for(unsigned cycle=0;cycle<2;cycle++){
  ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"registered mount");
  int fd=open("/mnt/stream.bin",O_RDWR);ck(fd>=0,"target");struct stat st;
  if(!cycle){put_stamp(fd,1,300,1,2000000000);put_stamp(fd,2,22,1,1900000000);ck(!fsync(fd),"first two dirty pages");}
  else{
   ck(!fstat(fd,&st)&&st.st_mtim.tv_sec==1900000000&&st.st_ctim.tv_sec==1900000000,"closed first group");
   put_stamp(fd,3,300,1,1800000000);ck(!fsync(fd),"first in new session");
   put_stamp(fd,4,512,128,1700000000);ck(!fsync(fd),"one syscall, two selected ranges");
  }
  ck(!close(fd)&&!umount("/mnt"),"clean checkpoint");
 }
 puts("CONTENT_TIME_SELECTED=PASS SWAP_GUEST=PASS");stop(1);return 0;
}
