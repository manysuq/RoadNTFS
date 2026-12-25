/* SPDX-License-Identifier: GPL-2.0-only */
/* Deterministic varied-size nested tree prepared and measured only in guest. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/mman.h>
#include <sys/reboot.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define GROUPS 16u
#define FILES 48u
#define CHUNK 65536u
#define PAGE 4096u
static void stop(int good){printf("READMIXED_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void load(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);ck(!close(fd),"close module");}
static void group_path(char *p,size_t n,unsigned group){snprintf(p,n,"/mnt/workspace/project-%02u/assets-%02u",group/4,group%4);}
static void name(char *p,size_t n,unsigned file){snprintf(p,n,"asset-%02u-%s",file,file%4==0?"данные.bin":file%4==1?"config.txt":file%4==2?"source.dat":"media.raw");}
static size_t length(unsigned group,unsigned file){
 static const size_t sizes[]={0,192,700,3901,5123,16384,49157,131089,524311,1048593};
 /* 31 tiny, 10 small, 5 medium, one 512K and occasionally one ~1MiB. */
 unsigned c=(file*17+group*11)%48;
 return sizes[c<4?0:c<14?1:c<23?2:c<31?3:c<37?4:c<41?5:c<44?6:c<46?7:c<47?8:group%2?9:7];
}
static unsigned char expected(unsigned g,unsigned f,size_t off){return ((g*17+f*11)+(off%251)*37+off/PAGE)%251;}
#ifdef READMIXED_PREP
static void prepare(void){
 load("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native seed mount");
 ck(!mkdir("/mnt/workspace",0755),"workspace");
 unsigned char *b=malloc(CHUNK);ck(b!=NULL,"pattern buffer");uint64_t total=0;
 for(unsigned g=0;g<GROUPS;g++){
  char p[256];if(!(g%4)){snprintf(p,sizeof(p),"/mnt/workspace/project-%02u",g/4);ck(!mkdir(p,0755),"project");}
  group_path(p,sizeof(p),g);ck(!mkdir(p,0755),"group");int d=open(p,O_RDONLY|O_DIRECTORY);ck(d>=0,"open group");
  for(unsigned f=0;f<FILES;f++){char n[80];name(n,sizeof(n),f);int fd=openat(d,n,O_WRONLY|O_CREAT|O_EXCL,0644);ck(fd>=0,"create asset");size_t len=length(g,f);
   for(size_t at=0;at<len;){size_t bytes=len-at<CHUNK?len-at:CHUNK;for(size_t i=0;i<bytes;i++)b[i]=expected(g,f,at+i);ck(write(fd,b,bytes)==(ssize_t)bytes,"seed write");at+=bytes;}
   ck(!close(fd),"close seed");total+=len;
  }ck(!close(d),"close group");
 }free(b);sync();ck(!umount("/mnt"),"seed unmount");printf("MIXED_PREP files=%u bytes=%llu\n",GROUPS*FILES,(unsigned long long)total);stop(1);
}
#else
static double now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock");return t.tv_sec*1000+t.tv_nsec/1000000.0;}
static double usec(struct timeval t){return t.tv_sec*1e6+t.tv_usec;}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0&&write(fd,"3\n",2)==2,"drop guest caches");ck(!close(fd),"drop close");}
static uint64_t sectors(void){FILE*f=fopen("/sys/block/vda/stat","r");ck(f!=NULL,"guest block stats");unsigned long long a,b,c;ck(fscanf(f,"%llu %llu %llu",&a,&b,&c)==3,"block stats");fclose(f);return c;}
static void setting(const char *p,const char *s){int fd=open(p,O_WRONLY|O_TRUNC);ck(fd>=0&&write(fd,s,strlen(s))==(ssize_t)strlen(s),"trace setting");close(fd);}
struct count{uint64_t files,bytes,sum;double list,stat,open,read;};
struct job{pthread_barrier_t *start;unsigned first,last,rep,mode;int timed;struct count c;};
static void wait_barrier(pthread_barrier_t *b){int rc=pthread_barrier_wait(b);ck(rc==0||rc==PTHREAD_BARRIER_SERIAL_THREAD,"barrier");}
/* Enumeration independent of NTFS on-disk order. Validate exact set before stat/open. */
static void enumerate(int d){int copy=dup(d);ck(copy>=0,"dup directory");DIR*dir=fdopendir(copy);ck(dir!=NULL,"fdopendir");uint64_t seen=0;struct dirent*e;
 while((errno=0,e=readdir(dir))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;unsigned f=0;
  if(sscanf(e->d_name,"asset-%02u-",&f)!=1||f>=FILES)ck(0,"unexpected entry");
  char n[80];name(n,sizeof(n),f);ck(!strcmp(n,e->d_name)&&!(seen&(1ULL<<f)),"exact name once");seen|=1ULL<<f;
 }ck(!errno&&seen==((1ULL<<FILES)-1),"complete directory listing");ck(!closedir(dir),"closedir");
}
static void group(struct job*j,unsigned g,unsigned char*b){
 char p[256];group_path(p,sizeof(p),g);double t=now();int d=open(p,O_RDONLY|O_DIRECTORY);ck(d>=0,"open group");enumerate(d);j->c.list+=now()-t;
 for(unsigned i=0;i<FILES;i++){
  unsigned f=j->mode==2?(i*17+j->rep*7+g*11)%FILES:i;char n[80];name(n,sizeof(n),f);size_t len=length(g,f);struct stat st;
  t=now();ck(!fstatat(d,n,&st,0)&&S_ISREG(st.st_mode)&&st.st_size==(off_t)len,"exact file stat");j->c.stat+=now()-t;j->c.files++;
  if(!j->mode)continue;
  t=now();int fd=openat(d,n,O_RDONLY);ck(fd>=0,"open asset");j->c.open+=now()-t;
  size_t start=0,end=len;if(j->mode==2&&len>PAGE){start=(len/PAGE>1?((f*11+j->rep*3+g*7)%(len/PAGE))*PAGE:0);end=start+PAGE;}
  for(size_t at=start;at<end;){size_t bytes=end-at<CHUNK?end-at:CHUNK;
   t=now();ck(pread(fd,b,bytes,at)==(ssize_t)bytes,"read asset");j->c.read+=now()-t;
   if(!j->timed)for(size_t k=0;k<bytes;k++)ck(b[k]==expected(g,f,at+k),"full byte oracle");
   for(size_t k=0;k<bytes;k+=PAGE){ck(b[k]==expected(g,f,at+k),"page oracle");j->c.sum+=b[k];}
   ck(b[bytes-1]==expected(g,f,at+bytes-1),"last byte oracle");j->c.sum+=b[bytes-1];j->c.bytes+=bytes;at+=bytes;
  }
  if(j->mode==1){t=now();ck(pread(fd,b,1,len)==0,"exact EOF");j->c.read+=now()-t;}
  if(!j->timed && len%PAGE) {
   size_t start=len & ~(PAGE-1), valid=len-start;
   const unsigned char *map=mmap(NULL,PAGE,PROT_READ,MAP_PRIVATE,fd,start);
   ck(map!=MAP_FAILED,"mmap last partial page");
   for(size_t k=0;k<valid;k++)ck(map[k]==expected(g,f,start+k),"mmap valid bytes");
   for(size_t k=valid;k<PAGE;k++)ck(map[k]==0,"mmap zero tail");
   ck(!munmap((void*)map,PAGE),"munmap");
  }
  t=now();ck(!close(fd),"close asset");j->c.open+=now()-t;
 }ck(!close(d),"close group");
}
static void *worker(void *a){struct job*j=a;unsigned char*b=malloc(CHUNK);ck(b!=NULL,"buffer");wait_barrier(j->start);for(unsigned g=j->first;g<j->last;g++)group(j,g,b);free(b);return NULL;}
static void work(const char *driver,unsigned rep,unsigned n,unsigned mode,int warm,int phase){
 pthread_t th[4];struct job jobs[4]={0};pthread_barrier_t start;ck(!pthread_barrier_init(&start,NULL,n+1),"barrier init");
 for(unsigned i=0;i<n;i++){jobs[i].start=&start;jobs[i].first=GROUPS*i/n;jobs[i].last=GROUPS*(i+1)/n;jobs[i].rep=rep;jobs[i].mode=mode;jobs[i].timed=phase!=2;ck(!pthread_create(&th[i],NULL,worker,&jobs[i]),"thread");}
 struct rusage r0,r1;ck(!getrusage(RUSAGE_SELF,&r0),"rusage");uint64_t io=sectors();double t=now();wait_barrier(&start);struct count c={0};
 for(unsigned i=0;i<n;i++){ck(!pthread_join(th[i],NULL),"join");c.files+=jobs[i].c.files;c.bytes+=jobs[i].c.bytes;c.sum+=jobs[i].c.sum;c.list+=jobs[i].c.list;c.stat+=jobs[i].c.stat;c.open+=jobs[i].c.open;c.read+=jobs[i].c.read;}
 double ms=now()-t;uint64_t io1=sectors();ck(!getrusage(RUSAGE_SELF,&r1)&&io1>=io,"rusage and sectors");
 ck(c.files==GROUPS*FILES,"exact file count");ck(!pthread_barrier_destroy(&start),"barrier destroy");printf("MIXED%s driver=%s mode=%u threads=%u rep=%u cache=%s ms=%.3f files=%llu bytes=%llu sum=%llu sectors=%llu list_ms=%.3f stat_ms=%.3f open_ms=%.3f read_ms=%.3f user_ms=%.3f kernel_ms=%.3f\n",phase==2?"VERIFY":phase==1?"PROFILE":"BENCH",driver,mode,n,rep,warm?"warm":"cold",ms,(unsigned long long)c.files,(unsigned long long)c.bytes,(unsigned long long)c.sum,(unsigned long long)(io1-io),c.list,c.stat,c.open,c.read,(usec(r1.ru_utime)-usec(r0.ru_utime))/1000,(usec(r1.ru_stime)-usec(r0.ru_stime))/1000);
}
static void trace_stats(const char*driver,int mode){unsigned found=0;for(int cpu=0;cpu<2;cpu++){char p[128],line[512];snprintf(p,sizeof(p),"/trace/trace_stat/function%d",cpu);FILE*f=fopen(p,"r");ck(f!=NULL,"trace stats");while(fgets(line,sizeof(line),f)){if(!strstr(line,strcmp(driver,"ntfs3")?"rntfs_":"ntfs_"))continue;printf("MIXEDTRACE driver=%s mode=%d cpu=%d %s",driver,mode,cpu,line);found++;}fclose(f);}ck(found>0,"trace records");}
static void variant(int rust,unsigned rep){const char *driver=rust==2?"baseline":rust?"rustntfs":"ntfs3";load(rust==2?"/rust_ntfs_baseline.ko":rust?"/rust_ntfs.ko":"/ntfs3.ko");ck(!mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"),"RO mount");
 for(unsigned n=1;n<=4;n*=4)for(unsigned mode=0;mode<3;mode++){drop();work(driver,rep,n,mode,0,0);work(driver,rep,n,mode,1,0);}
 if(rep==0){drop();work(driver,rep,1,1,0,2);setting("/trace/set_ftrace_filter",rust?"rntfs_*\n":"ntfs_*\n");for(int mode=0;mode<3;mode++){drop();setting("/trace/function_profile_enabled","1\n");work(driver,rep,1,mode,0,1);setting("/trace/function_profile_enabled","0\n");trace_stats(driver,mode);}setting("/trace/set_ftrace_filter","\n");}
 ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();}
#endif
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef READMIXED_PREP
 prepare();
#else
 mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/trace",0755);ck(!mount("proc","/proc","proc",0,NULL),"proc");ck(!mount("sysfs","/sys","sysfs",0,NULL),"sysfs");ck(!mount("tracefs","/trace","tracefs",0,NULL),"tracefs");for(unsigned rep=0;rep<6;rep++){
#ifdef READMIXED_COMPARE
 for(unsigned v=0;v<3;v++)variant((rep+v)%3,rep);
#else
 if(rep==4)break;variant(!(rep%2),rep);variant(rep%2,rep);
#endif
 }stop(1);
#endif
}
