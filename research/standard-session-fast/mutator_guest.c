/* SPDX-License-Identifier: GPL-2.0-only
 * Synthetic guest only: refused normal-FS metadata/allocation/mmap mutations
 * between two acknowledged fixed DATA batches. No raw writes. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/xattr.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1"
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static void deny(long r,int e,int alt,const char *tag){printf("MUTATOR_DENY %s rc=%ld errno=%d\n",tag,r,e);ck(r==-1&&(e==EOPNOTSUPP||(alt&&e==alt)),tag);}
#define DENY(expr,alt,tag) do{errno=0;long ret=(expr);int e=errno;deny(ret,e,alt,tag);}while(0)
static char msgs[1<<20];
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_FAST_SUMMARY "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);ck(p!=NULL,"trace");char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");ck(!syscall(SYS_finit_module,md,OPT,0),"load");close(md);
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;unsigned char data[4*B];
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 memset(data,0x9d,sizeof(data));ck(pwrite(f,data,sizeof(data),61*B)==(ssize_t)sizeof(data)&&!fsync(f),"first checked publish");
 DENY(open("/mnt/new.bin",O_CREAT|O_RDWR,0644),0,"create");
 DENY(mkdir("/mnt/newdir",0755),0,"mkdir");
 DENY(link("/mnt/stream.bin","/mnt/link.bin"),0,"hardlink");
 DENY(rename("/mnt/stream.bin","/mnt/moved.bin"),0,"rename");
 DENY(unlink("/mnt/stream.bin"),0,"unlink");
 DENY(open("/mnt/stream.bin",O_RDWR|O_TRUNC),0,"open-trunc");
 DENY(open("/mnt/stream.bin",O_RDWR|O_APPEND),0,"open-append");
 DENY(open("/mnt/stream.bin",O_RDWR|O_DIRECT),EINVAL,"open-direct");
 DENY(ftruncate(f,0),0,"truncate");DENY(fchmod(f,0600),0,"chmod");
 struct timespec times[2]={{1234567,0},{1234567,0}};
 DENY(futimens(f,times),0,"utimens");DENY(fsetxattr(f,"user.roadntfs-test","x",1,0),0,"xattr");
 DENY(fallocate(f,0,0,B),0,"fallocate");
 errno=0;void *m=mmap(NULL,B,PROT_READ|PROT_WRITE,MAP_SHARED,f,0);int me=errno;deny(m==MAP_FAILED?-1:0,me,ENODEV,"mmap");
 DENY(pwrite(f,data,1,1),0,"unaligned-write");
 ck(!fstat(f,&st)&&st.st_size==16777216,"unchanged logical size");
 memset(data,0x6a,sizeof(data));ck(pwrite(f,data,sizeof(data),320*B)==(ssize_t)sizeof(data)&&!fsync(f),"second checked publish");
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");trace();puts("MUTATOR_PASS");stop(1);return 0;
}
