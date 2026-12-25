/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/xattr.h>
#include <time.h>
#include <unistd.h>
static void stop(int good){printf("WOF_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected(size_t i,size_t unit,int mode){size_t n=i/unit,off=i%unit;if(mode==2)return 'A';if(mode==3)return (off*37+19)%251;if(mode==5)return (off&1)?'B':'A';if(mode==8)return off>=32700?'Z':(off&1)?'B':'A';
 if((mode==4||mode==6)&&n==2){static const unsigned char v[]={0xe8,0x32,0,0,0,0xe8,0xea,0xff,0xff,0xff,'A','B','C'};return v[off%sizeof(v)];}
 if((mode==6||mode==7)&&n==3)return 'C';
 switch(n){case 0:return 'A';case 1:return (off*37+19)%251;case 2:return (mode==1||mode==7)?((off%73)*17+23)%251:'B';default:return (off*13+3)%251;}}
struct read_worker {int fd;size_t unit,len;int mode,id;int failed;};
static void *concurrent_worker(void *arg){struct read_worker*w=arg;unsigned char b[257];for(size_t k=0;k<200;k++){size_t off=(k*977+w->id*1579+7)%(w->len-sizeof(b));if(pread(w->fd,b,sizeof(b),off)!=sizeof(b)){w->failed=1;break;}for(size_t j=0;j<sizeof(b);j++)if(b[j]!=expected(off+j,w->unit,w->mode)){w->failed=1;return NULL;}}return NULL;}
static void check_concurrent(int fd,size_t unit,size_t len,int mode){pthread_t threads[4];struct read_worker w[4];for(int i=0;i<4;i++){w[i]=(struct read_worker){.fd=fd,.unit=unit,.len=len,.mode=mode,.id=i,.failed=0};ck(!pthread_create(&threads[i],NULL,concurrent_worker,&w[i]),"WOF concurrent reader launch");}for(int i=0;i<4;i++){ck(!pthread_join(threads[i],NULL)&&!w[i].failed,"WOF concurrent pread exact");}}
static void check_folio(size_t unit,int mode){
 if(unit<4096)return;
 int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"WOF folio test open");
 ck(!posix_fadvise(fd,0,0,POSIX_FADV_RANDOM),"disable file readahead");
 unsigned char *p=mmap(NULL,unit,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"WOF folio probe mmap");unsigned char pages[8]={0};size_t count=unit/4096;ck(count<=sizeof(pages)&&!mincore(p,unit,pages),"cold folio residency");for(size_t i=0;i<count;i++)ck(!(pages[i]&1),"cold folio page not resident");
 unsigned char b;size_t off=unit-17;ck(pread(fd,&b,1,off)==1&&b==expected(off,unit,mode),"one-byte random compressed read");
 ck(!mincore(p,unit,pages),"post-read folio residency");for(size_t i=0;i<count;i++)ck(pages[i]&1,"all compression-unit pages resident from one random read");printf("WOF_FOLIO_RESIDENT pages=%zu unit=%zu\n",count,unit);
 ck(!munmap(p,unit),"folio probe unmap");close(fd);
}
static void check_lifetime(size_t unit,int mode){
 int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"WOF lifetime open");unsigned char *p=mmap(NULL,unit,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"WOF lifetime mmap");ck(!close(fd),"close original fd while mmap lives");for(size_t i=0;i<unit;i++)if(p[i]!=expected(i,unit,mode))stop(0);ck(!munmap(p,unit),"mmap after fd close exact");
 for(int k=0;k<8;k++){int a=open("/mnt/wof.bin",O_RDONLY),b=open("/mnt/wof.bin",O_RDONLY);ck(a>=0&&b>=0,"two ordinary WOF opens");ck(!posix_fadvise(a,0,0,POSIX_FADV_DONTNEED),"drop file pages only");unsigned char v[31];size_t off=unit/2;ck(pread(a,v,sizeof(v),off)==sizeof(v),"WOF reread after reopen");ck(!close(a),"close one WOF reader");ck(pread(b,v,sizeof(v),off)==sizeof(v),"second WOF reader still valid");for(size_t j=0;j<sizeof(v);j++)if(v[j]!=expected(off+j,unit,mode))stop(0);ck(!close(b),"close last WOF reader");}
}
static void check_file(size_t unit,int mode,int concurrency){size_t len=(mode==2||mode==3||mode==5||mode==8)?unit:3*unit+(mode==7?777:123);struct stat st;ck(!stat("/mnt/wof.bin",&st)&&S_ISREG(st.st_mode)&&st.st_size==(off_t)len,"WOF regular file size");int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"WOF open");if(concurrency)check_concurrent(fd,unit,len,mode);unsigned char *p=mmap(NULL,len,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"WOF mmap");for(size_t i=0;i<len;i++)if(p[i]!=expected(i,unit,mode)){fprintf(stderr,"WOF mismatch offset%zu: got%u expected%u\n",i,p[i],expected(i,unit,mode));stop(0);}ck(1,"WOF exact mmap data");ck(!munmap(p,len),"unmap");unsigned char b[257];size_t start=(mode==2||mode==3||mode==5||mode==8)?unit-300:unit-97;ck(pread(fd,b,sizeof(b),start)==sizeof(b),"WOF crossing chunk random read");for(size_t i=0;i<sizeof(b);i++)if(b[i]!=expected(start+i,unit,mode))stop(0);
 for(size_t k=0;k<37;k++){size_t off=(k*1777+91)%(len-31);ck(pread(fd,b,31,off)==31,"random WOF pread");for(size_t i=0;i<31;i++)if(b[i]!=expected(off+i,unit,mode))stop(0);}
 ck(pread(fd,b,sizeof(b),len-17)==17&&pread(fd,b,sizeof(b),len)==0,"WOF partial EOF exact");for(size_t i=0;i<17;i++)if(b[i]!=expected(len-17+i,unit,mode))stop(0);close(fd);}
static void __attribute__((unused)) check_all(const char *driver){
 #ifdef WOF_GEOMETRY
 const size_t units[]={4096,8192,16384,8192,4096};const int modes[]={1,1,1,1,1};const int count=5;
 #elif defined(WOF_EXTRA_ADS)
 const size_t units[]={8192,8192,8192};const int modes[]={1,1,1};const int count=3;
 #elif defined(WOF_XPRESS_ORACLE)
 const size_t units[]={4096,8192,16384};const int modes[]={7,7,7};const int count=3;
 #elif defined(WOF_LISTED)
 const size_t units[]={8192,8192,4096,8192,8192,8192};const int modes[]={1,1,2,1,1,1};const int count=6;
 #elif defined(WOF_LZX)
 const size_t units[]={32768,32768,32768,32768,32768,32768};const int modes[]={4,2,4,5,6,8};const int count=6;
 #elif defined(WOF_ALL)
 const size_t units[]={4096,8192,16384,4096,4096,8192};const int modes[]={1,1,1,2,3,1};const int count=6;
 #else
 const size_t units[]={4096};const int modes[]={0};const int count=1;
 #endif
 for(int i=0;i<count;i++){char dev[]="/dev/vda";dev[7]+=i;ck(!mount(dev,"/mnt",driver,MS_RDONLY,NULL),"WOF mount");if(!strcmp(driver,"rustntfs"))check_folio(units[i],modes[i]);check_file(units[i],modes[i],!strcmp(driver,"rustntfs"));if(!strcmp(driver,"rustntfs"))check_lifetime(units[i],modes[i]);char b[8];errno=0;ck(readlink("/mnt/wof.bin",b,sizeof(b))<0&&errno==EINVAL,"WOF is not symlink");if(!strcmp(driver,"rustntfs")){errno=0;ck(getxattr("/mnt/wof.bin","user.ntfs.stream.576f66436f6d7072657373656444617461",NULL,0)<0,"no compressed backing ADS alias");
#ifdef WOF_EXTRA_ADS
 errno=0;ck(getxattr("/mnt/wof.bin","user.ntfs.stream.4e6f746573",NULL,0)<0,"unrelated ADS stays unprojected on WOF");
#endif
 }ck(!umount("/mnt"),"WOF unmount");}
}
static void __attribute__((unused)) check_large(const char *driver){
 const unsigned long long boundary=1ULL<<32,total=boundary+123;struct stat st;struct timespec t0,t1;ck(!mount("/dev/vda","/mnt",driver,MS_RDONLY,NULL),"large WOF mount");clock_gettime(CLOCK_MONOTONIC,&t0);ck(!stat("/mnt/wof.bin",&st)&&S_ISREG(st.st_mode)&&(unsigned long long)st.st_size==total,"WOF >4GiB logical size");int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"large WOF open");clock_gettime(CLOCK_MONOTONIC,&t1);printf("WOF_LARGE_OPEN_US driver=%s us=%lld blocks=%lld\n",driver,(long long)(t1.tv_sec-t0.tv_sec)*1000000+(t1.tv_nsec-t0.tv_nsec)/1000,(long long)st.st_blocks);
 unsigned char bytes[128];unsigned long long offsets[]={0,16384-37,boundary-50,boundary,boundary+100};for(size_t k=0;k<sizeof(offsets)/sizeof(offsets[0]);k++){unsigned long long start=offsets[k];size_t n=total-start<sizeof(bytes)?total-start:sizeof(bytes);ck(pread(fd,bytes,sizeof(bytes),(off_t)start)==(ssize_t)n,"large WOF pread exact length");for(size_t i=0;i<n;i++){unsigned long long off=start+i;unsigned char expect=off<boundary?'A':((off-boundary)*13+3)%251;if(bytes[i]!=expect){fprintf(stderr,"large WOF mismatch %llu %u %u\n",off,bytes[i],expect);stop(0);}}}
 unsigned char *map=mmap(NULL,4096,PROT_READ,MAP_PRIVATE,fd,(off_t)(boundary-4096));ck(map!=MAP_FAILED,"large WOF mmap near 4GiB");for(int i=0;i<4096;i++)if(map[i]!='A')stop(0);ck(!munmap(map,4096),"large WOF unmap");ck(pread(fd,bytes,sizeof(bytes),(off_t)total)==0,"large WOF EOF");close(fd);ck(!umount("/mnt"),"large WOF unmount");
}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(WOF_LARGE)
 module("/ntfs3.ko");check_large("ntfs3");ck(!syscall(SYS_delete_module,"ntfs3",0),"unload stock");module("/rust_ntfs.ko");check_large("rustntfs");stop(1);
#elif defined(WOF_BAD_META) || defined(WOF_LISTED_BAD) || defined(WOF_EXTRA_ADS_BAD)
 module("/rust_ntfs.ko");for(char c='a';c<='p';c++){char dev[]="/dev/vda";dev[7]=c;if(access(dev,F_OK))break;ck(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed WOF image RO mount");errno=0;int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd<0&&(errno==EIO||errno==EOPNOTSUPP||errno==EINVAL),"invalid WOF metadata refuses inode");ck(!umount("/mnt"),"malformed unmount");}stop(1);
#elif defined(WOF_LZX_BAD)
 module("/rust_ntfs.ko");for(char c='a';c<='d';c++){char dev[]="/dev/vda";dev[7]=c;if(access(dev,F_OK))break;ck(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed LZX mount");int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"validated LZX map");unsigned char b[128];errno=0;ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"invalid LZX chunk read EIO");ck(pread(fd,b,sizeof(b),32768)==sizeof(b),"raw LZX chunk readable");for(size_t i=0;i<sizeof(b);i++)if(b[i]!=(i*37+19)%251)stop(0);errno=0;ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"no stale decoded LZX bytes");close(fd);ck(!umount("/mnt"),"malformed LZX unmount");}stop(1);
#elif defined(WOF_BAD_DATA)
 module("/rust_ntfs.ko");for(char c='a';c<='d';c++){char dev[]="/dev/vda";dev[7]=c;if(access(dev,F_OK))break;ck(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed compressed WOF mount");int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0,"valid WOF map open");unsigned char b[128];errno=0;ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"invalid compressed chunk refuses read");ck(pread(fd,b,sizeof(b),4096)==sizeof(b),"unaffected raw chunk still readable");for(size_t i=0;i<sizeof(b);i++)if(b[i]!=(i*37+19)%251)stop(0);errno=0;ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"no stale cached bytes after decode failure");close(fd);ck(!umount("/mnt"),"malformed data unmount");}stop(1);
#elif defined(WOF_RW)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"mutable mount");errno=0;ck(open("/mnt/wof.bin",O_RDONLY)<0&&errno==EOPNOTSUPP,"WOF inode disabled on mutable mount");ck(open("/mnt/wof.bin",O_WRONLY)<0,"WOF write open refused");ck(!umount("/mnt"),"mutable unmount");stop(1);
#else
 module("/ntfs3.ko");check_all("ntfs3");
 #ifdef WOF_CHECK
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload stock");module("/rust_ntfs.ko");check_all("rustntfs");
 #endif
 stop(1);
#endif
}
