/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual READ fault while sweeping selected large folio readahead.
 * Compare successful prefix bytes against independent host oracle,
 * no raw writes, no external writer or crash. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=32 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static char msgs[1<<20];
static unsigned char data[16*B],readbuf[32*B],expected[32*B];
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","I/O error"};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=msgs;while((p=strstr(p,tags[k]))!=NULL){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);p=end+1;}
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,OPT,0),"load");close(md);
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 unsigned limit=0;
 FILE *spec=fopen("/read-limit","r");ck(spec!=NULL&&fscanf(spec,"%u",&limit)==1&&!fclose(spec),"host native boundary");
 ck(limit>512&&limit<=4096,"bounded sweep");
 int qualified=access("/qualified",F_OK)==0;
 if(qualified){memset(data,0x39,sizeof(data));ck(pwrite(f,data,sizeof(data),1200*B)==(ssize_t)sizeof(data),"initial large owner");ck(!fsync(f),"first checked successful publication");puts("QUALIFIED_FIRST=PASS");}
 int oracle=open("/expected",O_RDONLY);ck(oracle>=0,"host DATA oracle");
 off_t pos=0;ssize_t bad=0;int er=0;
 while(pos<(off_t)limit*B){
    errno=0;bad=pread(f,readbuf,sizeof(readbuf),pos);er=errno;
    if(bad<0)break;
    ck(bad>0&&bad<=(ssize_t)sizeof(readbuf),"successful read progress");
    ck(pread(oracle,expected,(size_t)bad,pos)==bad,"oracle prefix");
    if(qualified){
       for(ssize_t i=0;i<bad;i++)if(pos+i>=1200*B&&pos+i<1216*B)expected[i]=0x39;
    }
    ck(!memcmp(readbuf,expected,(size_t)bad),"successful prefix exact");
    pos+=bad;
 }
 ck(bad==-1&&er==EIO,"actual grouped read error");ck(pos>0,"read ramped up before fault");
 ck(!close(oracle),"close oracle");
 errno=0;int x=fsync(f),ef=errno;ck(x==-1&&ef==EIO,"latched fsync must fail");
 memset(data,0x4a,sizeof(data));errno=0;ssize_t z=pwrite(f,data,sizeof(data),900*B);int ez=errno;
 ck(z==-1&&ez==EIO,"latched write must fail");
 close(f);ck(!umount("/mnt"),"unmount failed session");trace();
 printf("GROUP_READ_FAULT_RESULT read_errno=%d fsync_errno=%d next_write_errno=%d successful_bytes=%lld\n",er,ef,ez,(long long)pos);stop(1);return 0;
}
