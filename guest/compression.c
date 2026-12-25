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
#include <sys/mman.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
static void stop(int ok) { printf("COMPRESSION_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%s)\n",what,strerror(errno));stop(0);} printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected[262144],got[262144];
static void verify(const char*fs){
 check(!mount("/dev/vda","/mnt",fs,MS_RDONLY,NULL),"ro mount");
 int fd=open("/mnt/compressed.bin",O_RDONLY);check(fd>=0,"open compressed data");
 check(pread(fd,got,sizeof(got),0)==sizeof(got)&&!memcmp(got,expected,sizeof(got)),"full compressed read");
 check(pread(fd,got,421,65500)==421&&!memcmp(got,expected+65500,421),"cross-unit unaligned");
 check(pread(fd,got,8192,192000)==8192&&!memcmp(got,expected+192000,8192),"sparse to uncompressed unit");
 check(pread(fd,got,4096,sizeof(got)-17)==17&&!memcmp(got,expected+sizeof(got)-17,17),"EOF tail");
 unsigned char*p=mmap(NULL,sizeof(got),PROT_READ,MAP_PRIVATE,fd,0);
 check(p!=MAP_FAILED&&!memcmp(p,expected,sizeof(got)),"mmap compressed");
 munmap(p,sizeof(got));close(fd);
 fd=open("/mnt/partial.bin",O_RDONLY);check(fd>=0,"open partial compressed");
 memset(expected,'Z',7777);
 check(pread(fd,got,8192,0)==7777&&!memcmp(got,expected,7777),"partial initialized CU EOF");
 // Restore source used for next driver.
 memset(expected,'A',7777);
 close(fd);
 fd=open("/mnt/tiny.txt",O_RDONLY);check(fd>=0,"open resident compressed-flag data");
 check(read(fd,got,4096)==4&&!memcmp(got,"tiny",4),"resident compressed flag stores plain bytes");
 close(fd);
 check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 memset(expected,'A',65536);
#ifdef COMPRESSION_SMALL
 // 512 B clusters produce more CU mapping pairs. Keep valid fixture within
 // the reader's explicit 32-run bound while exercising the same data classes.
 memset(expected+32768,0,32768);
#endif
 for(size_t i=65536;i<131072;i++)expected[i]=i%256;
 memset(expected+131072,0,65536);
 unsigned x=0x12345678;
 for(size_t i=196608;i<262144;i++){x^=x<<13;x^=x>>17;x^=x<<5;expected[i]=x&255;}
 module("/rust_ntfs.ko");verify("rustntfs");
 check(!mount("/dev/vdb","/mnt","rustntfs",MS_RDONLY,NULL),"malformed fixture mount");
 int fd=open("/mnt/compressed.bin",O_RDONLY);check(fd>=0,"open malformed data");
 check(pread(fd,got,4096,0)==-1 && errno==EIO,"bad chunk header read fails closed");
 close(fd);check(!umount("/mnt"),"malformed fixture unmount");
 check(!mount("/dev/vdc","/mnt","rustntfs",MS_RDONLY,NULL),"bad token fixture mount");
 fd=open("/mnt/compressed.bin",O_RDONLY);check(fd>=0,"open bad token data");
 check(pread(fd,got,4096,0)==-1 && errno==EIO,"invalid backreference fails closed");
 close(fd);check(!umount("/mnt"),"bad token unmount");
 const char *badmeta[]={"/dev/vdd","/dev/vde","/dev/vdf"};
 for(size_t i=0;i<sizeof(badmeta)/sizeof(badmeta[0]);i++){
  check(!mount(badmeta[i],"/mnt","rustntfs",MS_RDONLY,NULL),"bad metadata mount");
  fd=open("/mnt/compressed.bin",O_RDONLY);check(fd<0,"bad compressed mapping refused");
  check(!umount("/mnt"),"bad metadata unmount");
 }
 check(!mount("/dev/vdg","/mnt","rustntfs",MS_RDONLY,NULL),"initialized-tail mount");
 fd=open("/mnt/compressed.bin",O_RDONLY);check(fd>=0,"open initialized-tail file");
 check(pread(fd,got,sizeof(got),0)==sizeof(got),"initialized-tail full read");
 check(!memcmp(got,expected,204000),"initialized prefix preserved");
 for(size_t i=204000;i<sizeof(got);i++)if(got[i])check(0,"uninitialized byte must be zero");
 check(1,"all uninitialized tail is zero despite backing data");close(fd);check(!umount("/mnt"),"tail unmount");
#ifdef COMPRESSION_SMALL
 check(!mount("/dev/vdh","/mnt","rustntfs",MS_RDONLY,NULL),"over-limit mount");
 fd=open("/mnt/compressed.bin",O_RDONLY);check(fd<0&&errno==EOPNOTSUPP,"over 32 runs safely refused");
 check(!umount("/mnt"),"over-limit unmount");
#endif
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");verify("ntfs3");
 check(!mount("/dev/vdg","/mnt","ntfs3",MS_RDONLY,NULL),"stock initialized-tail mount");
 fd=open("/mnt/compressed.bin",O_RDONLY);check(fd>=0,"stock initialized-tail open");
 check(pread(fd,got,sizeof(got),0)==sizeof(got)&&!memcmp(got,expected,204000),"stock initialized prefix");
 size_t nonzero=0,first_nonzero=sizeof(got);
 for(size_t i=204000;i<sizeof(got);i++)if(got[i]){if(!nonzero)first_nonzero=i;nonzero++;}
 printf("STOCK_INIT_TAIL_NONZERO=%zu FIRST=%zu (independent ntfscat/Rust require zero)\n",nonzero,first_nonzero);close(fd);check(!umount("/mnt"),"stock tail unmount");stop(1);
}
