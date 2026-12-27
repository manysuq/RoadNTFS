#include <pthread.h>
#include <sys/stat.h>
#define C_ITERS 24
#define C_BYTES (4*B)
static pthread_barrier_t together;
struct lane {int f;unsigned id;int check;uint64_t t[C_ITERS];};
static unsigned char value(unsigned lane,unsigned e,unsigned j){return (unsigned char)(lane*83+e*41+j*13+(j/B)*17);}
static void *writer(void *arg){
 struct lane *l=arg;unsigned char buf[C_BYTES],get[C_BYTES];struct stat st;ck(!fstat(l->f,&st)&&st.st_size==16LL*1024*1024,"real separate inode");
 for(unsigned e=0;e<C_ITERS;e++){
  off_t at=(off_t)(43+4*(e%17))*B;
  for(unsigned j=0;j<C_BYTES;j++)buf[j]=value(l->id,e,j);
  int br=pthread_barrier_wait(&together);ck(!br||br==PTHREAD_BARRIER_SERIAL_THREAD,"enter");
  uint64_t before=ns();ck(pwrite(l->f,buf,C_BYTES,at)==C_BYTES,"write");
  br=pthread_barrier_wait(&together);ck(!br||br==PTHREAD_BARRIER_SERIAL_THREAD,"overlapping fsync");
  ck(!fsync(l->f),"durable acknowledgement");l->t[e]=ns()-before;
  if(l->check){
   ck(!posix_fadvise(l->f,at,C_BYTES,POSIX_FADV_DONTNEED),"evict own unchanged pages");
   ck(pread(l->f,get,C_BYTES,at)==C_BYTES&&!memcmp(get,buf,C_BYTES),"fresh visible after fsync");
  }
 }
 return NULL;
}
int main(void){if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","7\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int native=access("/nls_utf8.ko",F_OK)==0,init=access("/prepare",F_OK)==0,co=access("/cohort",F_OK)==0,check=access("/check",F_OK)==0;
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}else module("/rust_ntfs.ko",co?"cohort_ms=3":"cohort_ms=0");
 uint64_t start=ns();ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":init?"experimental_redo_async_init,GEN_FLAGS":"experimental_redo_async,GEN_FLAGS,experimental_redo_buffered_full_page"),"mount");
 if(init){ck(!umount("/mnt"),"prepared");stop(1);}
 struct lane l[2];memset(l,0,sizeof(l));l[0].f=open("/mnt/stream.bin",O_RDWR);l[1].f=open("/mnt/lab-reserved.bin",O_RDWR);ck(l[0].f>=0&&l[1].f>=0,"open both");
 struct stat a,b;ck(!fstat(l[0].f,&a)&&!fstat(l[1].f,&b)&&a.st_ino!=b.st_ino,"different owners");
 struct io m=used();uint64_t begin=ns();ck(!pthread_barrier_init(&together,NULL,2),"barrier");
 pthread_t th[2];for(unsigned i=0;i<2;i++){l[i].id=i;l[i].check=check;ck(!pthread_create(&th[i],NULL,writer,&l[i]),"thread");}
 for(unsigned i=0;i<2;i++)ck(!pthread_join(th[i],NULL),"join");uint64_t warm=ns();
 for(unsigned i=0;i<2;i++)ck(!close(l[i].f),"close");ck(!umount("/mnt"),"final native drain");
 uint64_t end=ns();struct io z=used();
 printf("CO_TIME mount_ns=%llu ack_window_ns=%llu total_ns=%llu cold_total_ns=%llu rd=%llu wr=%llu fl=%llu\n",(unsigned long long)(begin-start),(unsigned long long)(warm-begin),(unsigned long long)(end-begin),(unsigned long long)(end-start),z.rd-m.rd,z.wr-m.wr,z.fl-m.fl);
 for(unsigned i=0;i<2;i++)for(unsigned e=0;e<C_ITERS;e++)printf("CO_ACK owner=%u e=%u ns=%llu\n",i,e,(unsigned long long)l[i].t[e]);
 stop(1);return 0;
}
