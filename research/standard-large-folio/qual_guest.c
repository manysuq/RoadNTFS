/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual synthetic 64KiB folio short copy, disjoint subpage dirty mask,
 * raw-cache/openers fallback and ordinary small 4KiB write. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1"
#define FAST BASE " standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"
#define OPT FAST " standard_large_folio_pages=16"
#define MOUNT "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static unsigned char expected[32*B],got[32*B],buf[32*B],old[B];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static int flag(const char*p){return access(p,F_OK)==0;}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
}
static void check_bytes(int f,size_t n,off_t pos,const unsigned char *want){
 ck(pread(f,got,n,pos)==(ssize_t)n&&!memcmp(got,want,n),"exact file bytes");
}
static void refault(int f,size_t n,off_t pos,const unsigned char *want){
 ck(!posix_fadvise(f,pos,n,POSIX_FADV_DONTNEED),"drop verified file data");check_bytes(f,n,pos,want);
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int bad=flag("/bad"),nofast=flag("/nofast"),nodirect=flag("/nodirect"),wave=flag("/badwave"),admission=flag("/admission"),
     shortcopy=flag("/short"),fault=flag("/fault"),warm=flag("/warm"),partial=flag("/partial"),
     small=flag("/small"),held=flag("/raw-open"),cached=flag("/raw-cache");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 const char *opts=bad?FAST " standard_large_folio_pages=2":
     nodirect?BASE " standard_normal_contract_fast=1 standard_cold_wave=1 standard_large_folio_pages=16":
     wave?OPT " standard_read_wave=1":OPT;
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,opts,0),"load");close(md);
 if(bad||nofast||nodirect||wave||admission){
    errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":MOUNT),e=errno;
    ck(admission?x==0:x==-1&&e==EINVAL,"admission expected");
    if(!x)ck(!umount("/mnt"),"ordinary admission close");
    trace();printf("LARGE_ADMISSION rc=%d errno=%d\n",x,e);stop(1);return 0;
 }
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,MOUNT),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int of=open("/expected",O_RDONLY);ck(of>=0&&read(of,expected,sizeof(expected))==(ssize_t)sizeof(expected)&&!close(of),"host old bytes");
 const off_t off=64*B;
 ssize_t n=0;int er=0;
 if(shortcopy||fault){
    unsigned char *p=mmap(NULL,17*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    ck(p!=MAP_FAILED,"map test user bytes");memset(p,0x6a,17*B);
    if(fault)ck(!mprotect(p,17*B,PROT_NONE),"entire input inaccessible");
    else ck(!mprotect(p+3*B,14*B,PROT_NONE),"guard after two pages and 128B");
    errno=0;n=pwrite(f,p+B-128,16*B,off);er=errno;
    if(fault)ck(n==-1&&er==EFAULT,"actual EFAULT");
    else {ck(n==2*B+128,"actual short copy of cold large folio");memset(expected,0x6a,(size_t)n);}
    ck(!munmap(p,17*B),"unmap guard");
    check_bytes(f,16*B,off,expected);
    ck(!fsync(f),"checked fence after fault or short copy");
    refault(f,16*B,off,expected);
 }else if(held||cached){
    memset(buf,0x38,16*B);n=pwrite(f,buf,16*B,off);
    ck(n==16*B&&!fsync(f),"first checked large owner");
    refault(f,16*B,off,buf);
    unsigned long long native;FILE *map=fopen("/physical","r");ck(map!=NULL,"native host oracle offset");
    ck(fscanf(map,"%llu",&native)==1&&native%B==0&&native+B<=128ull*1024*1024,"host offset");fclose(map);
    int ex=open("/old-page",O_RDONLY);ck(ex>=0&&read(ex,old,B)==B&&!close(ex),"host old page");
    int raw=open("/dev/vda",O_RDONLY);ck(raw>=0,"raw readonly fixture");
    ck(pread(raw,got,B,(off_t)native)==B&&!memcmp(got,old,B),"preload old sector");
    if(cached){ck(!close(raw),"drop opener retain cache");raw=-1;}
    memset(buf,0x81,16*B);ck(pwrite(f,buf,16*B,320*B)==16*B&&!fsync(f),"coherent checked large owner");
    if(raw<0)raw=open("/dev/vda",O_RDONLY);
    ck(raw>=0&&pread(raw,got,B,(off_t)native)==B&&!memcmp(got,buf,B),"raw sees exact new subpage");
    ck(!close(raw),"raw close");refault(f,16*B,320*B,buf);
 }else if(small){
    memset(buf,0x73,B);n=pwrite(f,buf,B,off);
    ck(n==B&&!fsync(f),"single 4K checked write");
    memcpy(expected,buf,B);refault(f,32*B,off,expected);
 }else{
    memset(buf,0x38,sizeof(buf));n=pwrite(f,buf,sizeof(buf),off);
    ck(n==(ssize_t)sizeof(buf)&&!fsync(f),"checked two large owners");
    if(warm){memset(buf,0x5d,sizeof(buf));ck(pwrite(f,buf,sizeof(buf),off)==(ssize_t)sizeof(buf)&&!fsync(f),"checked warm overwrite");}
    if(partial){
        /* Two disjoint subpages of one already-cached 64KiB owner; the other
         * 14 pages MUST NOT become DATA descriptors on the second fence. */
        memset(buf+3*B,0x72,B);memset(buf+11*B,0x84,B);
        ck(pwrite(f,buf+3*B,B,off+3*B)==B,"first dirty subpage");
        ck(pwrite(f,buf+11*B,B,off+11*B)==B,"second dirty subpage");
        ck(!fsync(f),"exact subset checked fence");
    }
    check_bytes(f,sizeof(buf),off,buf);refault(f,sizeof(buf),off,buf);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary close");trace();
 printf("LARGE_QUAL_RESULT rc=%zd errno=%d\n",n,er);stop(1);return 0;
}
