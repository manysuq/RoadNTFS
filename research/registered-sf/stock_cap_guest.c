/* SPDX-License-Identifier: GPL-2.0-only
 * One app executable, equal prepared ordinary I/O, timestamps captured
 * at live fstat, no readback or console I/O within measured work.
 * Include the existing disposable /dev/vda guest accounting helpers. */
#include <sys/stat.h>
#include <sys/klog.h>
#define C_MAX 128
#define W_MAX (128*1024)
static unsigned char in[C_MAX][W_MAX];
static char msgs[1<<20];
int main(void){
 int stock=access("/nls_utf8.ko",F_OK)==0;
 int small=access("/small",F_OK)==0,per=access("/per_mib",F_OK)==0;
 const unsigned calls=small?64:128,width=small?4*B:32*B,step=small?1:per?8:128;
 uint64_t sy[C_MAX],pw[C_MAX],last,marks[C_MAX],cm[C_MAX];unsigned nsync=0;
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko",access("/legacy",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=1 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1 joint_fixed_pipeline=1 joint_fixed_late_checkpoint=1":
  access("/wide",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=1 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1 joint_fixed_pipeline=1 joint_fixed_late_checkpoint=1 joint_s_layout=1":
  access("/adaptive",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=1 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1 joint_fixed_pipeline=1 joint_fixed_late_checkpoint=1 joint_s_layout=2":
  access("/capacity",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=1 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1":
  access("/pack",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=2 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1 joint_fixed_pipeline=1 joint_fixed_pack=1":
  access("/pipe",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=2 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1 joint_fixed_pipeline=1":
  access("/wave",F_OK)==0?
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=2 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1 joint_fixed_wave=1":
  "typed_delay_ms=60000 s_window_pages=2048 joint_policy=2 joint_fixed_pages=4 extent_submit=1 borrow_folios=1 admission_mode=1 census_mode=2 joint_fixed_trace=1");
 int entropy=access("/entropy",F_OK)==0,pressure=access("/pressure",F_OK)==0,revisit=access("/revisit",F_OK)==0;
 for(unsigned e=0;e<calls;e++){
    if(!entropy){
        for(unsigned i=0;i<width;i++)in[e][i]=(unsigned char)((e+1)*57+(i/B)*29+(i%B)*5);
    }else{
        uint64_t state=0xd6e8feb86659fd93ULL^((uint64_t)(e+1)*0x9e3779b97f4a7c15ULL);
        for(unsigned i=0;i<width;i+=8){
            uint64_t x=(state+=0x9e3779b97f4a7c15ULL);
            x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;x=(x^(x>>27))*0x94d049bb133111ebULL;x^=x>>31;
            for(unsigned j=0;j<8;j++)in[e][i+j]=(unsigned char)(x>>(8*j));
        }
    }
 }
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 const char *opt=stock?"iocharset=utf8":"experimental_overwrite";
 struct io boot=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,opt),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target logical size");
 struct io pre=used();uint64_t start=ns();last=start;
 for(unsigned e=0;e<calls;e++){
  off_t pos=pressure?(off_t)(32+e*13)*B:revisit?(off_t)(e<16?61+4*e:e<40?320+13*(e-16):e<56?61+4*(e-40):900+13*(e-56))*B:
    small?(off_t)(61+e*4)*B:(off_t)e*width;
  uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;
  ck(!fstat(f,&st)&&st.st_size==16777216,"live SI");
  marks[e]=((uint64_t)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100;
  cm[e]=((uint64_t)st.st_ctim.tv_sec+11644473600ULL)*10000000ULL+st.st_ctim.tv_nsec/100;
  if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");last=ns();sy[nsync++]=last-t;}
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");
 uint64_t end=ns();struct io z=used();
 printf("MATCH_RESULT mount_ns=%llu warm_ns=%llu cold_ns=%llu drain_ns=%llu mount_read_sectors=%llu warm_read_sectors=%llu cold_read_sectors=%llu warm_write_sectors=%llu cold_write_sectors=%llu warm_flush=%llu cold_flush=%llu\n",
   (unsigned long long)(start-begin),(unsigned long long)(end-start),(unsigned long long)(end-begin),(unsigned long long)(end-last),
   pre.rd-boot.rd,z.rd-pre.rd,z.rd-boot.rd,z.wr-pre.wr,z.wr-boot.wr,z.fl-pre.fl,z.fl-boot.fl);
 for(unsigned e=0;e<calls;e++)printf("MATCH_PW %u %llu %llu %llu\n",e,(unsigned long long)pw[e],(unsigned long long)marks[e],(unsigned long long)cm[e]);
 for(unsigned e=0;e<nsync;e++)printf("MATCH_FS %u %llu\n",e,(unsigned long long)sy[e]);
 if(!stock){
  int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"log");msgs[nr]=0;char *str=msgs;
  while((str=strstr(str,"JOINT_ROUTE epoch="))!=NULL){
   char *end=strchr(str,'\n');ck(end!=NULL,"route");printf("MATCH_ROUTE %.*s\n",(int)(end-str),str);str=end+1;
  }
  str=msgs;
  while((str=strstr(str,"F_PIPE_"))!=NULL){
   char *end=strchr(str,'\n');ck(end!=NULL,"pipeline");printf("MATCH_PIPE %.*s\n",(int)(end-str),str);str=end+1;
  }
  str=msgs;
  while((str=strstr(str,"S_INTERVAL epoch="))!=NULL){
   char *end=strchr(str,'\n');ck(end!=NULL,"reserve interval");printf("MATCH_SLOT %.*s\n",(int)(end-str),str);str=end+1;
  }
  str=msgs;
  while((str=strstr(str,"SUPER_HOME epoch="))!=NULL){
   char *end=strchr(str,'\n');ck(end!=NULL,"checkpoint");printf("MATCH_C %.*s\n",(int)(end-str),str);str=end+1;
  }
  str=msgs;
  while((str=strstr(str,"F4_TRANSPORT wave="))!=NULL){
   char *end=strchr(str,'\n');ck(end!=NULL,"transport");printf("MATCH_TRANSPORT %.*s\n",(int)(end-str),str);str=end+1;
  }
 }
 stop(1);return 0;
}
