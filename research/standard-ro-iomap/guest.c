/* SPDX-License-Identifier: GPL-2.0-only
 * Guest-only test, actual O_DIRECT pread(s), never a write to the disk. */
#include <sys/klog.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <sys/mman.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
#define FULL (16u*1024*1024)
#define MAXCALL 256
static unsigned char expected[FULL],result[FULL] __attribute__((aligned(4096)));
static uint64_t times[2][MAXCALL];
static char msgs[1<<20];
static uint64_t cpu_ns(void){struct timespec t;ck(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t),"cpu clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static size_t off_at(unsigned i,int random){return random?(size_t)((17u+31u*i)%4096u)*B:(size_t)i*32*B;}
static void reject(ssize_t ret,int code,const char *label){ck(ret==-1&&errno==code,label);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int stock=access("/nls_utf8.ko",F_OK)==0,random=access("/random",F_OK)==0,buffered=access("/buffered",F_OK)==0,neg=access("/negative",F_OK)==0;
 size_t width=random?B:32*B;unsigned calls=random?256:128;
 int oracle=open("/expected",O_RDONLY);ck(oracle>=0,"native expected");
 size_t n=0;while(n<FULL){ssize_t a=read(oracle,expected+n,FULL-n);ck(a>0,"read expected");n+=a;}ck(!close(oracle),"close expected");
 memset(result,0,FULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int dev=open("/dev/vda",O_RDONLY),ro=0;ck(dev>=0&&!ioctl(dev,BLKROGET,&ro)&&ro==1&&!close(dev),"physically read-only guest device");
 ctl("/proc/sys/kernel/printk","3\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko",buffered?"standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1":"standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1 ro_iomap=1");
 struct io boot=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rntfsroiodio",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"standard_native_audit"),"mount read-only");
 int f=open("/mnt/stream.bin",O_RDONLY|(buffered?0:O_DIRECT));ck(f>=0,"target open");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==FULL,"target size");
 ck(!!(fcntl(f,F_GETFL)&O_DIRECT)==!buffered,"expected open direct flag");
 if(random)ck(!posix_fadvise(f,0,0,POSIX_FADV_RANDOM),"same random advice");
 uint64_t open_done=ns();struct io open_io=used();
 ck(open_io.wr==boot.wr&&open_io.fl==boot.fl,"RO mount zero writes/flushes");
 printf("READ_OPEN ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",(unsigned long long)(open_done-begin),open_io.rd-boot.rd,open_io.wr-boot.wr,open_io.fl-boot.fl);
 if(!stock){
   int bad=open("/mnt/stream.bin",O_RDWR);ck(bad<0&&(errno==EROFS||errno==EACCES),"write open denied");
   if(buffered){bad=open("/mnt/stream.bin",O_RDONLY|O_DIRECT);ck(bad<0,"direct disabled by default");}
 }
 for(unsigned phase=0;phase<2;phase++){
   struct io pre=used();uint64_t cp=cpu_ns(),start=ns();
   for(unsigned i=0;i<calls;i++){
     uint64_t a=ns();ck(pread(f,result+(size_t)i*width,width,(off_t)off_at(i,random))==(ssize_t)width,"exact pread");times[phase][i]=ns()-a;
   }
   uint64_t end=ns(),ce=cpu_ns();struct io post=used();
   for(unsigned i=0;i<calls;i++)ck(!memcmp(result+(size_t)i*width,expected+off_at(i,random),width),"byte exact readback");
   ck(post.wr==pre.wr&&post.fl==pre.fl,"no write or flush");
   printf("READ_PHASE phase=%u calls=%u bytes=%zu ns=%llu cpu_ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",phase,calls,calls*width,(unsigned long long)(end-start),(unsigned long long)(ce-cp),post.rd-pre.rd,post.wr-pre.wr,post.fl-pre.fl);
   for(unsigned i=0;i<calls;i++)printf("READ_CALL %u %u %llu\n",phase,i,(unsigned long long)times[phase][i]);
 }
 if(neg){
   ck(!stock&&!buffered,"negative test arm");struct io pre=used();
   reject(pread(f,result,B,1),EINVAL,"unaligned file offset");reject(pread(f,result+1,B,0),EINVAL,"unaligned user pointer");reject(pread(f,result,B-1,0),EINVAL,"unaligned length");
   reject(pread(f,result,33*B,0),EINVAL,"bounded request length");reject(pread(f,result,2*B,FULL-B),EINVAL,"EOF crossing");
   ck(pread(f,result,B,FULL)==0,"aligned EOF");
   reject(pwrite(f,result,B,0),EBADF,"O_RDONLY VFS write refusal");
   struct io post=used();ck(post.rd==pre.rd&&post.wr==pre.wr&&post.fl==pre.fl,"all unsupported requests no block I/O");
   /* Opening a different file may legitimately read directory/MFT pages. */
   int bad=open("/mnt/lab-reserved.bin",O_RDONLY|O_DIRECT);ck(bad<0,"non-target direct refused");
   struct iovec vec[2]={{result,B},{result+B,B}};
   ck(preadv(f,vec,2,0)==2*B&&!memcmp(result,expected,2*B),"aligned direct readv");
   void *notouch=mmap(NULL,B,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(notouch!=MAP_FAILED,"negative user memory");
   reject(pread(f,notouch,B,0),EFAULT,"faulted destination");ck(!munmap(notouch,B),"release negative destination");
   ck(pread(f,result,B,0)==B&&!memcmp(result,expected,B),"post fault good read");
   puts("RO_IOMAP_NEGATIVE=PASS");
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary readonly unmount");
 struct io z=used();ck(z.wr==boot.wr&&z.fl==boot.fl,"whole mount zero writes/flushes");
 if(!stock){
   int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"cohort trace");msgs[nr]=0;
   const char *tags[]={"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP "};
   for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){
     char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char *e=strchr(p,'\n');ck(e!=NULL,"summary end");printf("%.*s\n",(int)(e-p),p);
   }
 }
 puts("READ_EXACT=PASS");stop(1);return 0;
}
