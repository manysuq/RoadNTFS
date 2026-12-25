/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define UNIT 8192u
#define CORE (4u<<20)
#define LOGICAL (CORE+123)
static void stop(int good){printf("WOF_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected(size_t off){if(off>=CORE)return ((off-CORE)*13+3)%251;size_t rel=off%UNIT;switch((off/UNIT)%4){case 0:return 'A';case 1:return (rel*37+19)%251;case 2:return ((rel%73)*17+23)%251;default:return 'B';}}
struct rd{int fd,id,fail;};
static void *worker(void *arg){struct rd*r=arg;unsigned char buf[311];for(size_t k=0;k<256;k++){size_t off=(k*17777+r->id*35391+97)%(LOGICAL-sizeof(buf));if(pread(r->fd,buf,sizeof(buf),off)!=sizeof(buf)){r->fail=1;return NULL;}for(size_t i=0;i<sizeof(buf);i++)if(buf[i]!=expected(off+i)){r->fail=1;return NULL;}}return NULL;}
static void test(const char*driver,int index){char dev[]="/dev/vda";dev[7]+=index;ck(!mount(dev,"/mnt",driver,MS_RDONLY,NULL),"fragmented WOF mount");struct stat st;int fd=open("/mnt/wof.bin",O_RDONLY);ck(fd>=0&&!fstat(fd,&st)&&S_ISREG(st.st_mode)&&st.st_size==LOGICAL,"fragmented WOF open size");printf("WOF_FRAG_STAT driver=%s image=%d blocks=%lld\n",driver,index,(long long)st.st_blocks);
 if(!strcmp(driver,"rustntfs")){pthread_t threads[4];struct rd r[4];for(int i=0;i<4;i++){r[i]=(struct rd){fd,i,0};ck(!pthread_create(&threads[i],NULL,worker,&r[i]),"thread");}for(int i=0;i<4;i++)ck(!pthread_join(threads[i],NULL)&&!r[i].fail,"exact concurrent fragmented pread");}
 else{struct rd r={fd,0,0};worker(&r);ck(!r.fail,"native fragmented pread");}
 unsigned char*p=mmap(NULL,LOGICAL,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"fragmented WOF mmap");for(size_t i=0;i<LOGICAL;i++)if(p[i]!=expected(i)){fprintf(stderr,"mismatch offset %zu got %u expect %u\n",i,p[i],expected(i));stop(0);}ck(!munmap(p,LOGICAL),"unmap");unsigned char b[257];ck(pread(fd,b,sizeof(b),LOGICAL-17)==17&&pread(fd,b,sizeof(b),LOGICAL)==0,"fragmented EOF");for(int i=0;i<17;i++)ck(b[i]==expected(LOGICAL-17+i),"tail byte");close(fd);ck(!umount("/mnt"),"unmount");printf("WOF_FRAG_EXACT driver=%s image=%d\n",driver,index);}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/ntfs3.ko");for(int i=0;i<2;i++)test("ntfs3",i);ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");module("/rust_ntfs.ko");for(int i=0;i<2;i++)test("rustntfs",i);ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");stop(1);}
