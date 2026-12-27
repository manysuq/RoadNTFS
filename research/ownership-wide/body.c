#include <sys/klog.h>
/* PID1 after inherited smoke helpers; seeded 2 MiB is constructed BEFORE timer. */
#define WPAGES 32
static unsigned char in[ITERS][B*WPAGES];
static char msgs[1<<20];
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int native=access("/nls_utf8.ko",F_OK)==0,vector=access("/scalar",F_OK)!=0;
 unsigned group=access("/group8",F_OK)==0?8:1;ck(ITERS%group==0,"whole epochs");
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko",vector?"typed_delay_ms=60000 wide_vector=1":"typed_delay_ms=60000 wide_vector=0");
 int repeat=access("/repeat",F_OK)==0;
 for(unsigned e=0;e<ITERS;e++)for(unsigned j=0;j<B*WPAGES;j++)in[e][j]=(unsigned char)(e*61+(j/B)*37+(j%B)*11);
 struct io boot=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":"experimental_overwrite"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct io p=used();
 uint64_t start=ns(),fs=start,ack[ITERS],wr[ITERS],sync[ITERS],last=start;unsigned n=0;
 for(unsigned e=0;e<ITERS;e++){
   uint64_t a=ns();ck(pwrite(f,in[e],sizeof(in[e]),(off_t)(repeat?0:e)*sizeof(in[e]))==(ssize_t)sizeof(in[e]),"one full 128KiB pwrite");uint64_t b=ns();wr[e]=b-a;
   if((e+1)%group==0){ck(!fsync(f),"fsync");fs=ns();sync[n]=fs-b;ack[n++]=fs-last;last=fs;}
 }
 struct io a=used();ck(!close(f),"close");ck(!umount("/mnt"),"drain");uint64_t end=ns();struct io z=used();
 printf("WIDE_RESULT mode=%s group=%u repeat=%d calls=%d size=%zu acks=%u mount_open_ns=%llu mount_open_rd=%llu warm_ns=%llu drain_ns=%llu cold_total_ns=%llu rd=%llu wr=%llu flush=%llu\n",
 native?"stock":vector?"vector":"scalar",group,repeat,ITERS,sizeof(in[0]),n,(unsigned long long)(start-begin),p.rd-boot.rd,(unsigned long long)(end-start),(unsigned long long)(end-fs),(unsigned long long)(end-begin),z.rd-p.rd,z.wr-p.wr,z.fl-p.fl);
 for(unsigned i=0;i<n;i++)printf("ACK_CLOCK e=%u ns=%llu sync=%llu\n",i,(unsigned long long)ack[i],(unsigned long long)sync[i]);
 for(unsigned i=0;i<ITERS;i++)printf("WRITE_CLOCK e=%u ns=%llu\n",i,(unsigned long long)wr[i]);
 (void)a;
 if(!native){int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"read diagnostic summaries after timing");msgs[nr]=0;char *str=msgs;
  while((str=strstr(str,"RANGE_DATA pages="))!=NULL){unsigned pages=0;ck(sscanf(str,"RANGE_DATA pages=%u",&pages)==1&&pages>0,"DATA marker");printf("WB_DECISION pages=%u\n",pages);str++;}}
 stop(1);return 0;
}
