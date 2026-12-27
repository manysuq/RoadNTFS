/* Compile after ordinary guest console/disk accounting helpers. Common app
 * binary in all modes; initial native rename and WAL setup are not timed. */
#include <sys/stat.h>
#define C_MAX 128
#define W_MAX (128*1024)
static unsigned char in[C_MAX][W_MAX];
int main(void){
 int stock=access("/nls_utf8.ko",F_OK)==0, mode=access("/generic",F_OK)==0;
 int init=access("/initialise",F_OK)==0, rename_arena=access("/rename",F_OK)==0;
 int narrow=access("/narrow",F_OK)==0;
 unsigned calls=narrow?64:128,width=narrow?4*B:32*B,step=narrow?1:8;
 uint64_t sy[C_MAX],pw[C_MAX],last;unsigned nsync=0;
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}else module("/rust_ntfs.ko",mode?"wal_pipeline=1":"typed_delay_ms=60000");
 if(rename_arena){
  ck(stock&&!init&&!mount("/dev/vda","/mnt","ntfs3",MS_NOSUID|MS_NODEV|MS_NOATIME,"iocharset=utf8"),"native preparation mount");
  ck(!rename("/mnt/.rustntfs-standby","/mnt/.rustntfs-journal"),"rename dormant arena");ck(!umount("/mnt"),"ordinary preparation unmount");stop(1);
 }
 for(unsigned e=0;e<calls;e++)for(unsigned i=0;i<width;i++)in[e][i]=narrow?(unsigned char)(e*61+i*11+(i/B)*17):(unsigned char)(e*61+i/B*37+i%B*11);
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 const char *opt=stock?"iocharset=utf8":!mode?"experimental_overwrite":init?"experimental_redo_async_init," GENERIC_FLAGS:"experimental_redo_async," GENERIC_FLAGS ",experimental_redo_buffered_full_page";
 struct io boot=used();uint64_t begin=ns();ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,opt),"mount");
 if(init){ck(mode&&!umount("/mnt"),"ordinary WAL preparation unmount");stop(1);}
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct io pre=used();uint64_t start=ns();last=start;
 for(unsigned e=0;e<calls;e++){
  off_t pos=narrow?(off_t)(61+e*4)*B:(off_t)e*width;
  uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;
  if((e+1)%step==0){ck(!fsync(f),"fsync");last=ns();sy[nsync++]=last-b;}
 }
 struct stat st;ck(!fstat(f,&st),"final live timestamps");ck(!close(f)&&!umount("/mnt"),"ordinary drain");uint64_t end=ns();struct io z=used();
 printf("COMMON_RESULT warm_ns=%llu cold_ns=%llu drain_ns=%llu mount_read_sectors=%llu read_sectors=%llu write_sectors=%llu flush=%llu\n",(unsigned long long)(end-start),(unsigned long long)(end-begin),(unsigned long long)(end-last),pre.rd-boot.rd,z.rd-pre.rd,z.wr-pre.wr,z.fl-pre.fl);
 printf("LIVE_SI %lld %lu %lld %lu\n",(long long)st.st_mtim.tv_sec,(unsigned long)st.st_mtim.tv_nsec,(long long)st.st_ctim.tv_sec,(unsigned long)st.st_ctim.tv_nsec);
 for(unsigned e=0;e<calls;e++)printf("PW %u %llu\n",e,(unsigned long long)pw[e]);
 for(unsigned e=0;e<nsync;e++)printf("FS %u %llu\n",e,(unsigned long long)sy[e]);
 stop(1);return 0;
}
