/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual fixed synthetic file read, cold then same open-file warm.
 * The independently supplied expected full file is read before mounting.
 * Per-read timing excludes comparison; no raw writes, timestamps suppressed.
 * Includes range_bench_init.c helper prefix. */
#include <sys/klog.h>
#include <sys/stat.h>
#define FULL (16*1024*1024)
#define MAXCALL 256
static unsigned char expected[FULL],result[FULL];
static uint64_t times[2][MAXCALL];
static char msgs[1<<20];
static uint64_t cpu_ns(void){
 struct timespec t;ck(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t),"cpu clock");
 return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
static size_t off_at(unsigned i,int random){
 return random?(size_t)((17u+31u*i)%4096u)*B:(size_t)i*32*B;
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int stock=access("/nls_utf8.ko",F_OK)==0,random=access("/random",F_OK)==0;
 size_t width=random?B:32*B;unsigned calls=random?256:128;
 int oracle=open("/expected",O_RDONLY);ck(oracle>=0,"native host expected");
 size_t n=0;
 while(n<FULL){ssize_t a=read(oracle,expected+n,FULL-n);ck(a>0,"read expected");n+=a;}
 ck(!close(oracle),"close expected");
 memset(result,0,FULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko","standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1");
 struct io boot=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"),"mount");
 int f=open("/mnt/stream.bin",O_RDONLY);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==FULL,"target logical size");
 if(random)ck(!posix_fadvise(f,0,0,POSIX_FADV_RANDOM),"same random access advice");
 uint64_t open_done=ns();struct io open_io=used();
 printf("READ_OPEN ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",
     (unsigned long long)(open_done-begin),open_io.rd-boot.rd,open_io.wr-boot.wr,open_io.fl-boot.fl);
 for(unsigned phase=0;phase<2;phase++){
    struct io pre=used();uint64_t cp=cpu_ns(),start=ns();
    for(unsigned i=0;i<calls;i++){
       uint64_t a=ns();ck(pread(f,result+(size_t)i*width,width,(off_t)off_at(i,random))==(ssize_t)width,"exact ordinary pread");
       times[phase][i]=ns()-a;
    }
    uint64_t end=ns(),ce=cpu_ns();struct io post=used();
    for(unsigned i=0;i<calls;i++)
       ck(!memcmp(result+(size_t)i*width,expected+off_at(i,random),width),"byte exact readback");
    printf("READ_PHASE phase=%u calls=%u bytes=%zu ns=%llu cpu_ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",
         phase,calls,(size_t)calls*width,(unsigned long long)(end-start),(unsigned long long)(ce-cp),
         post.rd-pre.rd,post.wr-pre.wr,post.fl-pre.fl);
    for(unsigned i=0;i<calls;i++)printf("READ_CALL %u %u %llu\n",phase,i,(unsigned long long)times[phase][i]);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");
 if(!stock){
    int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"trace");msgs[nr]=0;
    const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};
    for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){
       char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char *e=strchr(p,'\n');ck(e!=NULL,"summary end");
       printf("%.*s\n",(int)(e-p),p);
    }
 }
 puts("READ_EXACT=PASS");stop(1);return 0;
}
