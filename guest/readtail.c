/* SPDX-License-Identifier: GPL-2.0-only */
/* Private synthetic partial-EOF file; full data/zero mmap tail and actual I/O errors. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#define PAGE 4096u
#define LEN 5123u
static unsigned char buf[8192];
static void stop(int good){printf("READTAIL_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",s,errno);stop(0);}printf("PASS: %s\n",s);}
static unsigned char expected(size_t off){return (off*37+off/512*11)%251;}
static void valid(const unsigned char *p,size_t off,size_t n){for(size_t i=0;i<n;i++)if(p[i]!=expected(off+i))ck(0,"pattern byte");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 ck(klogctl(8,NULL,8)>=0,"guest debug loglevel");
#ifdef READTAIL_NATIVE
 const char*module="/ntfs3.ko",*fs="ntfs3";
#else
 const char*module="/rust_ntfs.ko",*fs="rustntfs";
#endif
 int m=open(module,O_RDONLY);ck(m>=0&&!syscall(SYS_finit_module,m,"",0),"module load");close(m);
 mkdir("/trace",0755);ck(!mount("tracefs","/trace","tracefs",0,NULL),"tracefs");
#ifndef READTAIL_NATIVE
 int t=open("/trace/set_ftrace_filter",O_WRONLY|O_TRUNC);const char filter[]="rntfs_tail_end_io\n";
 ck(t>=0&&write(t,filter,sizeof(filter)-1)==sizeof(filter)-1,"tail trace filter");close(t);
 t=open("/trace/function_profile_enabled",O_WRONLY|O_TRUNC);ck(t>=0&&write(t,"1\n",2)==2,"tail trace enable");close(t);
#endif
 ck(!mount("/dev/vda","/mnt",fs,MS_RDONLY,
#ifdef READTAIL_NATIVE
 "iocharset=utf8"
#else
 NULL
#endif
 ),"RO mount");
 int fd=open("/mnt/tail.bin",O_RDONLY);ck(fd>=0,"file open");struct stat st;ck(!fstat(fd,&st)&&st.st_size==LEN,"exact EOF");
 // Check unaffected data first even if readahead reaches the fault.
 ck(pread(fd,buf,PAGE,0)==PAGE,"unaffected first page");valid(buf,0,PAGE);
 errno=0;ssize_t n=pread(fd,buf,LEN-PAGE,PAGE);
#ifdef READTAIL_PERM
 ck(n<0&&errno==EIO,"permanent failed EOF sector not published");
 unsigned char *map=mmap(NULL,PAGE,PROT_READ,MAP_PRIVATE,fd,PAGE);ck(map!=MAP_FAILED,"mmap last page");
 pid_t pid=fork();ck(pid>=0,"fault child");if(!pid){volatile unsigned char x=map[1000];(void)x;_exit(9);}
 int status;ck(waitpid(pid,&status,0)==pid&&WIFSIGNALED(status)&&WTERMSIG(status)==SIGBUS,"failed partial EOF mmap SIGBUS");ck(!munmap(map,PAGE),"unmap");
#else
#ifdef READTAIL_ONCE
 if(n!=(ssize_t)(LEN-PAGE)){ck(n>=0||errno==EIO,"once short/EIO");if(n>0)valid(buf,PAGE,n);posix_fadvise(fd,PAGE,PAGE,POSIX_FADV_DONTNEED);n=pread(fd,buf,LEN-PAGE,PAGE);}
#endif
 ck(n==LEN-PAGE,"exact final bytes");valid(buf,PAGE,n);ck(pread(fd,buf,1,LEN)==0,"read EOF");
 ck(!posix_fadvise(fd,0,0,POSIX_FADV_DONTNEED),"drop file cache before mmap");
 unsigned char *map=mmap(NULL,PAGE,PROT_READ,MAP_PRIVATE,fd,PAGE);ck(map!=MAP_FAILED,"mmap final partial page");
 ck(!madvise(map,PAGE,MADV_RANDOM),"demand-only mmap");
 unsigned char resident=0xff;ck(!mincore(map,PAGE,&resident)&&!(resident&1),"mmap genuinely cold");
 valid(map,PAGE,LEN-PAGE);for(size_t i=LEN-PAGE;i<PAGE;i++)if(map[i])ck(0,"nonzero EOF mmap tail");ck(!munmap(map,PAGE),"all 3069 mmap tail bytes zero");
#endif
 ck(!close(fd),"close");ck(!umount("/mnt"),"unmount");
#ifndef READTAIL_NATIVE
 t=open("/trace/function_profile_enabled",O_WRONLY|O_TRUNC);ck(t>=0&&write(t,"0\n",2)==2,"tail trace disable");close(t);
 int found=0;for(int cpu=0;cpu<2;cpu++){char p[128],line[512];snprintf(p,sizeof(p),"/trace/trace_stat/function%d",cpu);FILE*f=fopen(p,"r");ck(f!=NULL,"trace stats");while(fgets(line,sizeof(line),f)){if(strstr(line,"rntfs_tail_end_io")){unsigned long long calls=0;char name[128];if(sscanf(line,"%127s %llu",name,&calls)==2&&calls)found=1;}if(strstr(line,"rntfs_"))printf("TAILTRACE %s",line);}fclose(f);}
 ck(found,"actual EOF BIO completion observed");
#endif
 ck(!syscall(SYS_delete_module,
#ifdef READTAIL_NATIVE
 "ntfs3"
#else
 "rust_ntfs"
#endif
 ,0),"module unload");stop(1);
}
