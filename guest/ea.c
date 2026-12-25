/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/xattr.h>
#include <unistd.h>
#define PREFIX "user.ntfs.ea."
static unsigned char value[65536];static char listing[65536];
static void stop(int good){printf("EA_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) show(const char*p){ssize_t n=listxattr(p,listing,sizeof(listing));ck(n>=0,"native list EA");for(size_t off=0;off<(size_t)n;){size_t len=strnlen(listing+off,n-off);ck(len<(size_t)n-off,"native NUL name");ssize_t sz=getxattr(p,listing+off,NULL,0);printf("NATIVE_EA %s %s %zd\n",p,listing+off,sz);off+=len+1;}}
static void __attribute__((unused)) xname(char *out,const char *prefix,const unsigned char *name,size_t n){static const char hex[]="0123456789abcdef";strcpy(out,prefix);size_t pos=strlen(prefix);for(size_t i=0;i<n;i++){out[pos++]=hex[name[i]>>4];out[pos++]=hex[name[i]&15];}out[pos]=0;}
static void __attribute__((unused)) projected(char *out,const char *name){xname(out,PREFIX,(const unsigned char*)name,strlen(name));}
static size_t __attribute__((unused)) exact_value(const char *p,const char *name,size_t n){ssize_t sz=getxattr(p,name,NULL,0);if(sz!=(ssize_t)n)fprintf(stderr,"EA %s %s expected %zu got %zd errno %d\n",p,name,n,sz,errno);ck(sz==(ssize_t)n,"get length exact");if(n>1){errno=0;ck(getxattr(p,name,value,n-1)<0&&errno==ERANGE,"get short buffer ERANGE");}ck(getxattr(p,name,value,sizeof(value))==(ssize_t)n,"get exact length");return n;}
static void __attribute__((unused)) list_exact(const char *path,const char **ea,size_t ne,const char **streams,size_t ns){
 ssize_t n=listxattr(path,NULL,0);ck(n>=0&&(size_t)n<=sizeof(listing),"listxattr length query");if(n>1){errno=0;ck(listxattr(path,listing,n-1)<0&&errno==ERANGE,"list short buffer ERANGE");}ck(listxattr(path,listing,sizeof(listing))==n,"list exact size");size_t count=0;unsigned long seen=0;
 for(size_t off=0;off<(size_t)n;){size_t len=strnlen(listing+off,n-off);ck(len<(size_t)n-off,"list name NUL terminated");int matched=0;for(size_t i=0;i<ne+ns;i++){char x[256];if(i<ne)projected(x,ea[i]);else xname(x,"user.ntfs.stream.",(const unsigned char*)streams[i-ne],strlen(streams[i-ne]));if(!strcmp(x,listing+off)){ck(!(seen&(1ul<<i)),"no duplicate projected names");seen|=1ul<<i;matched=1;break;}}
 if(!matched){fprintf(stderr,"unexpected EA/ADS name %s\n",listing+off);}ck(matched,"exact namespace list entry");count++;off+=len+1;}
 ck(count==ne+ns,"exact list count");
}
static void __attribute__((unused)) hidden(const char *path,const char *raw){char x[256];projected(x,raw);errno=0;ck(getxattr(path,x,NULL,0)<0&&errno==ENODATA,"privileged EA not projected");}
static void __attribute__((unused)) base(void){char b[128];const char text[]="Hello from the Rust NTFS kernel driver!\n";int fd=open("/mnt/hello.txt",O_RDONLY);ck(fd>=0&&read(fd,b,sizeof(b))==sizeof(text)-1&&!memcmp(b,text,sizeof(text)-1),"ordinary unnamed data unchanged");close(fd);}
static void __attribute__((unused)) good_check(int many){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock native EA oracle mount");base();exact_value("/mnt/hello.txt","user.alpha",5);ck(!memcmp(value,"alpha",5),"native resident bytes");exact_value("/mnt/hello.txt","user.empty",0);exact_value("/mnt/large.bin","user.blob",4200);for(size_t i=0;i<4200;i++)if(value[i]!=(i*37+19)%251)ck(0,"native blob mismatch");exact_value("/mnt/large.bin","user.Case",5);ck(!memcmp(value,"upper",5),"native Case");exact_value("/mnt/large.bin","user.case",5);ck(!memcmp(value,"lower",5),"native case");exact_value("/mnt/large.bin","trusted.hidden",6);ck(!memcmp(value,"secret",6),"native privileged fixture present");exact_value("/mnt/ea-dir","user.dir",9);ck(!memcmp(value,"directory",9),"native directory EA");ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"unload stock");
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"Rust EA RO mount");base();const char *hello[]={"user.alpha","user.empty"};const char *large[]={"user.blob","user.Case","user.case"};const char *dir[]={"user.dir"};const char *stream[]={"Meta"};const char *many_streams[]={"Meta","extra0","extra1","extra2","extra3","extra4","extra5","extra6","extra7","extra8","extra9"};
 list_exact("/mnt/hello.txt",hello,2,many?many_streams:stream,many?11:1);list_exact("/mnt/large.bin",large,3,NULL,0);list_exact("/mnt/ea-dir",dir,1,NULL,0);list_exact("/mnt/plain.txt",NULL,0,NULL,0);
 char x[256];projected(x,"user.alpha");exact_value("/mnt/hello.txt",x,5);ck(!memcmp(value,"alpha",5),"projected resident bytes");projected(x,"user.empty");exact_value("/mnt/hello.txt",x,0);
 projected(x,"user.blob");exact_value("/mnt/large.bin",x,4200);for(size_t i=0;i<4200;i++)if(value[i]!=(i*37+19)%251)ck(0,"projected blob mismatch");ck(1,"projected nonresident bytes exact");
 projected(x,"user.Case");exact_value("/mnt/large.bin",x,5);ck(!memcmp(value,"upper",5),"exact Case preserved");projected(x,"user.case");exact_value("/mnt/large.bin",x,5);ck(!memcmp(value,"lower",5),"exact case preserved");projected(x,"user.dir");exact_value("/mnt/ea-dir",x,9);ck(!memcmp(value,"directory",9),"projected directory bytes");
 hidden("/mnt/large.bin","trusted.hidden");hidden("/mnt/ea-dir","$LXUID");hidden("/mnt/ea-dir","$LXGID");hidden("/mnt/ea-dir","$LXMOD");
 errno=0;ck(getxattr("/mnt/hello.txt","user.alpha",NULL,0)<0,"no ordinary EA name alias");errno=0;ck(getxattr("/mnt/hello.txt",PREFIX "Ff",NULL,0)<0&&errno==EINVAL,"noncanonical hex refuses");errno=0;ck(getxattr("/mnt/plain.txt",PREFIX "00",NULL,0)<0&&errno==EINVAL,"NUL query refuses even with no visible EA");projected(x,"missing");errno=0;ck(getxattr("/mnt/hello.txt",x,NULL,0)<0&&errno==ENODATA,"missing EA ENODATA");
 exact_value("/mnt/hello.txt","user.ntfs.stream.4d657461",3);ck(!memcmp(value,"ads",3),"ADS value independent of EA");projected(x,"user.alpha");ck(setxattr("/mnt/hello.txt",x,"z",1,0)<0&&removexattr("/mnt/hello.txt",x)<0,"EA mutation prohibited");ck(!umount("/mnt"),"Rust unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef EA_PREPARE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock RW EA preparation");
 ck(!setxattr("/mnt/hello.txt","user.alpha","alpha",5,0),"native resident EA");
 ck(!setxattr("/mnt/hello.txt","user.empty","",0,0),"native empty EA");
 for(size_t i=0;i<4200;i++)value[i]=(i*37+19)%251;
 ck(!setxattr("/mnt/large.bin","user.blob",value,4200,0),"native nonresident EA");
 ck(!setxattr("/mnt/large.bin","user.Case","upper",5,0),"native case EA");
 ck(!setxattr("/mnt/large.bin","user.case","lower",5,0),"native case distinction");
 ck(!setxattr("/mnt/large.bin","trusted.hidden","secret",6,0),"native trusted EA fixture");
 char longname[141];memcpy(longname,"user.",5);memset(longname+5,'n',135);longname[140]=0;
 ck(!setxattr("/mnt/large.bin",longname,"long",4,0),"native long name beyond projection cap");
 ck(!mkdir("/mnt/ea-dir",0755),"native directory");ck(!setxattr("/mnt/ea-dir","user.dir","directory",9,0),"native directory EA");
 int fd=open("/mnt/plain.txt",O_CREAT|O_WRONLY,0644);ck(fd>=0,"plain native file");close(fd);
 show("/mnt/hello.txt");show("/mnt/large.bin");show("/mnt/ea-dir");sync();ck(!umount("/mnt"),"stock preparation unmount");stop(1);
#elif defined(EA_CHECK) || defined(EA_LISTED)
 #ifdef EA_LISTED
 good_check(1);
 #else
 good_check(0);
 #endif
 stop(1);
#elif defined(EA_MALFORMED) || defined(EA_LISTED_MALFORMED) || defined(EA_SPLIT_MALFORMED)
 module("/rust_ntfs.ko");for(char c='a';c<='h';c++){char dev[]="/dev/vda";dev[7]=c;if(access(dev,F_OK))break;ck(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed EA image mount");base();char x[256];
 #ifdef EA_SPLIT_MALFORMED
 const int resident=0;
 #elif defined(EA_LISTED_MALFORMED)
 const int resident=c<'d';
 #else
 const int resident=c<'f';
 #endif
 const char *file=resident?"/mnt/hello.txt":"/mnt/large.bin";projected(x,resident?"user.alpha":"user.blob");errno=0;ck(getxattr(file,x,NULL,0)<0&&(errno==EIO||errno==EOPNOTSUPP||errno==E2BIG),"malformed EA get refuses");errno=0;ck(listxattr(file,listing,sizeof(listing))<0&&(errno==EIO||errno==EOPNOTSUPP||errno==E2BIG),"malformed EA list refuses");ck(!umount("/mnt"),"malformed unmount");}stop(1);
#elif defined(EA_WIN_RAW)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"Windows-style raw EA mount");base();const char *ea[]={"WIN\xff","bare"};const char *stream[]={"Meta"};list_exact("/mnt/hello.txt",ea,2,stream,1);char x[256];unsigned char raw[]={0x57,0x49,0x4e,0xff};xname(x,PREFIX,raw,sizeof(raw));exact_value("/mnt/hello.txt",x,4);ck(!memcmp(value,"data",4),"raw non-UTF8 EA name exact");projected(x,"bare");exact_value("/mnt/hello.txt",x,0);ck(!umount("/mnt"),"Windows EA unmount");stop(1);
#elif defined(EA_RW)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"experimental RW mount");base();char x[256];projected(x,"user.alpha");errno=0;ck(getxattr("/mnt/hello.txt",x,NULL,0)<0&&errno==EOPNOTSUPP,"EA get disabled on mutable mount");errno=0;ck(listxattr("/mnt/hello.txt",listing,sizeof(listing))<0&&errno==EOPNOTSUPP,"EA list disabled on mutable mount");projected(x,"user.dir");errno=0;ck(getxattr("/mnt/ea-dir",x,NULL,0)<0&&errno==EOPNOTSUPP,"directory EA disabled on mutable mount");ck(setxattr("/mnt/hello.txt",x,"x",1,0)<0,"no mutable EA API");ck(!umount("/mnt"),"RW unmount");stop(1);
#else
#error EA mode required
#endif
}
