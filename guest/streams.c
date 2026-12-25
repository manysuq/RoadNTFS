/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#define PREFIX "user.ntfs.stream."
static unsigned char value[65536];
static char listing[65536];
static void stop(int ok) { printf("STREAM_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) xname(char *out,const char *name){static const char hex[]="0123456789abcdef";strcpy(out,PREFIX);size_t pos=strlen(PREFIX);for(const unsigned char*p=(const unsigned char*)name;*p;p++){out[pos++]=hex[*p>>4];out[pos++]=hex[*p&15];}out[pos]=0;}
static void base(const char *p){int fd=open(p,O_RDONLY);char b[8];check(fd>=0&&read(fd,b,sizeof(b))==4&&!memcmp(b,"base",4),"unnamed data unchanged");close(fd);}
static void __attribute__((unused)) list_exact(const char *path,const char **names,size_t count){
 ssize_t required=listxattr(path,NULL,0);check(required>=0&&(size_t)required<=sizeof(listing),"listxattr length query");
 if(required>1){errno=0;check(listxattr(path,listing,required-1)<0&&errno==ERANGE,"listxattr short buffer ERANGE");}
 check(listxattr(path,listing,sizeof(listing))==required,"listxattr exact size");
 size_t found=0;unsigned long bits=0;
 for(size_t off=0;off<(size_t)required;){size_t n=strnlen(listing+off,required-off);check(n<(size_t)required-off,"list name NUL terminated");int matched=0;for(size_t k=0;k<count;k++){char name[256];xname(name,names[k]);if(!strcmp(name,listing+off)){check(!(bits&(1ul<<k)),"unique stream name");bits|=1ul<<k;matched=1;break;}}
  if(!matched)fprintf(stderr,"unexpected xattr: %s\n",listing+off);
  check(matched,"canonical exact stream name");found++;off+=n+1;
 }
 check(found==count,"exact stream list count, no ordinary/security names");
}
static size_t __attribute__((unused)) read_stream(const char *path,const char *name,size_t n){char x[256];xname(x,name);
 check(getxattr(path,x,NULL,0)==(ssize_t)n,"getxattr length query");
 if(n>1){errno=0;check(getxattr(path,x,value,n-1)<0&&errno==ERANGE,"getxattr short buffer ERANGE");}
 check(getxattr(path,x,value,sizeof(value))==(ssize_t)n,"getxattr full exact length");return n;}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef STREAMS_RW
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"experimental RW mount");
 base("/mnt/note.bin");errno=0;check(getxattr("/mnt/note.bin",PREFIX "4d657461",value,sizeof(value))<0&&errno==EOPNOTSUPP,"named streams disabled on mutable mount");
 errno=0;check(listxattr("/mnt/note.bin",listing,sizeof(listing))<0&&errno==EOPNOTSUPP,"list disabled on mutable mount");
 check(setxattr("/mnt/note.bin",PREFIX "4d657461","x",1,0)<0,"no stream mutation");check(!umount("/mnt"),"unmount");
#else
 check(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"plain stream mount");
 base("/mnt/note.bin");base("/mnt/data.bin");base("/mnt/longname.bin");base("/mnt/plain.txt");base("/mnt/literal:colon.txt");base("/mnt/listed.bin");
 const char *listed_names[]={"stream-0","stream-1","stream-2","stream-3","stream-4","stream-5","stream-6","stream-7","stream-8","stream-9"};
 list_exact("/mnt/listed.bin",listed_names,10);
 for(unsigned k=0;k<10;k++){read_stream("/mnt/listed.bin",listed_names[k],200);for(size_t i=0;i<200;i++)if(value[i]!=k)check(0,"listed stream byte mismatch");}
 check(1,"all 10 native listed stream values exact");
 const char *notes[]={"Meta","Beta","Привет.标签","empty"};list_exact("/mnt/note.bin",notes,4);
 read_stream("/mnt/note.bin","Meta",5);check(!memcmp(value,"hello",5),"resident Meta bytes");
 read_stream("/mnt/note.bin","Beta",4);check(!memcmp(value,"beta",4),"resident Beta bytes");
 read_stream("/mnt/note.bin","Привет.标签",7);check(!memcmp(value,"unicode",7),"Unicode exact stream bytes");read_stream("/mnt/note.bin","empty",0);
 const char *data[]={"blob","huge"};list_exact("/mnt/data.bin",data,2);
 read_stream("/mnt/data.bin","blob",42000);for(size_t i=0;i<42000;i++)if(value[i]!=(i*37+(i>>9)+13)%251)check(0,"nonresident byte mismatch");check(1,"nonresident exact data");
 errno=0;check(getxattr("/mnt/data.bin",PREFIX "68756765",NULL,0)<0&&errno==E2BIG,"oversized stream explicit E2BIG");
 list_exact("/mnt/longname.bin",NULL,0);list_exact("/mnt/plain.txt",NULL,0);
 char boundary[120];memset(boundary,'n',119);boundary[119]=0;const char *boundary_names[]={boundary};list_exact("/mnt/boundary.bin",boundary_names,1);
 read_stream("/mnt/boundary.bin",boundary,65536);for(size_t i=0;i<65536;i++)if(value[i]!='B')check(0,"maximum xattr bytes");check(1,"max 255-byte name and 65536-byte value exact");
 errno=0;check(getxattr("/mnt/note.bin",PREFIX "6d657461",NULL,0)<0&&errno==ENODATA,"exact case, no alias");
 errno=0;check(getxattr("/mnt/note.bin",PREFIX "4D657461",NULL,0)<0&&errno==EINVAL,"noncanonical uppercase hex refused");
 errno=0;check(getxattr("/mnt/note.bin",PREFIX "00",NULL,0)<0&&errno==EINVAL,"NUL component refused");
 errno=0;check(getxattr("/mnt/note.bin",PREFIX "zz",NULL,0)<0&&errno==EINVAL,"invalid hex refused");
 errno=0;check(getxattr("/mnt/note.bin",PREFIX "ff",NULL,0)<0&&errno==EINVAL,"invalid UTF8 refused");
 check(getxattr("/mnt/note.bin","user.Meta",NULL,0)<0,"no ordinary xattr alias");
 errno=0;check(open("/mnt/note.bin:Meta",O_RDONLY)<0&&errno==ENOENT,"no colon path alias");
 check(setxattr("/mnt/note.bin",PREFIX "4d657461","x",1,0)<0,"setxattr prohibited");check(removexattr("/mnt/note.bin",PREFIX "4d657461")<0,"removexattr prohibited");
 check(!umount("/mnt"),"plain unmount");
 check(!mount("/dev/vdb","/mnt","rustntfs",MS_RDONLY,NULL),"compressed stream mount");base("/mnt/compressed.bin");const char *zip[]={"zip"};list_exact("/mnt/compressed.bin",zip,1);
 read_stream("/mnt/compressed.bin","zip",60000);for(size_t i=0;i<60000;i++)if(value[i]!='A')check(0,"compressed stream byte mismatch");check(1,"compressed stream exact data");check(!umount("/mnt"),"compressed unmount");
 check(!mount("/dev/vdc","/mnt","rustntfs",MS_RDONLY,NULL),"sparse stream mount");base("/mnt/data.bin");read_stream("/mnt/data.bin","blob",42000);
 for(size_t i=0;i<42000;i++) { if(value[i]!=(i>=4096&&i<8192?0:(i*37+(i>>9)+13)%251))check(0,"sparse stream byte mismatch"); }
 check(1,"sparse stream exact data and stale backing hole zeroed");check(!umount("/mnt"),"sparse unmount");
 for(char c='d';c<='f';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed stream mount");base("/mnt/note.bin");
  errno=0;check(listxattr("/mnt/note.bin",listing,sizeof(listing))<0&&errno==EIO,"bad stream list refused");
  errno=0;check(getxattr("/mnt/note.bin",PREFIX "4d657461",value,sizeof(value))<0&&errno==EIO,"bad stream get refused");check(!umount("/mnt"),"bad unmount");}
 check(!mount("/dev/vdg","/mnt","rustntfs",MS_RDONLY,NULL),"initialized-tail stream mount");read_stream("/mnt/data.bin","blob",42000);
 for(size_t i=0;i<42000;i++){if(value[i]!=(i>=8193?0:(i*37+(i>>9)+13)%251))check(0,"initialized-tail stream bytes");}
 check(1,"named uninitialized tail zeroed");check(!umount("/mnt"),"tail unmount");
 check(!mount("/dev/vdh","/mnt","rustntfs",MS_RDONLY,NULL),"bad allocation stream mount");base("/mnt/data.bin");
 errno=0;check(getxattr("/mnt/data.bin",PREFIX "626c6f62",NULL,0)<0&&errno==EIO,"invalid named allocation query refused");check(!umount("/mnt"),"bad allocation unmount");
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock unnamed mount");base("/mnt/note.bin");base("/mnt/data.bin");base("/mnt/listed.bin");errno=0;int colon=open("/mnt/literal:colon.txt",O_RDONLY);printf("STOCK_LITERAL_COLON_OPEN=%d errno=%d (native ntfscat/Rust exact literal verified)\n",colon,errno);if(colon>=0)close(colon);check(!umount("/mnt"),"stock unmount");
#endif
 stop(1);
}
