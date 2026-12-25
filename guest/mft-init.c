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
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int good){printf("MFT_INIT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) verify(void){char buf[128];const char data[]="Hello from the Rust NTFS kernel driver!\n";int fd=open("/mnt/hello.txt",O_RDONLY);ck(fd>=0&&read(fd,buf,sizeof(buf))==sizeof(data)-1&&!memcmp(buf,data,sizeof(data)-1),"existing native data exact");close(fd);}
static void __attribute__((unused)) stats(const char *phase){struct statfs s;ck(!statfs("/mnt",&s),"statfs");printf("MFT_INIT_STATS phase=%s files=%llu free_files=%llu blocks=%llu free_blocks=%llu\n",phase,(unsigned long long)s.f_files,(unsigned long long)s.f_ffree,(unsigned long long)s.f_blocks,(unsigned long long)s.f_bfree);}
static void __attribute__((unused)) verify_mount(const char*opt,const char*phase){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"mount explicit option");verify();stats(phase);ck(!umount("/mnt"),"unmount");}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"native stock remount");verify();ck(!umount("/mnt"),"native unmount");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef MFT_INIT_INITIALIZE
 verify_mount("experimental_journal_init","init");stop(1);
#elif defined(MFT_INIT_GROW) || defined(MFT_INIT_ALLOCATE_GROW)
 #ifdef MFT_INIT_ALLOCATE_GROW
 verify_mount("experimental_mft_allocate","grown");
 #else
 verify_mount("experimental_mft_init","grown");
 #endif
 verify_mount("experimental_journal","reopen");native();stop(1);
#elif defined(MFT_INIT_RECOVER)
 errno=0;ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0,"ordinary RO must not bypass reserved custom journal");
 verify_mount("experimental_journal","recovered");native();stop(1);
#elif defined(MFT_INIT_FAIL) || defined(MFT_INIT_RECOVERY_FAIL) || defined(MFT_INIT_ALLOCATE_FAIL)
 const char *opt="experimental_mft_init";
 #ifdef MFT_INIT_ALLOCATE_FAIL
 opt="experimental_mft_allocate";
 #endif
 #ifdef MFT_INIT_RECOVERY_FAIL
 opt="experimental_journal";
 #endif
 if(!mount("/dev/vda","/mnt","rustntfs",0,opt)){verify();stats("completed");ck(!umount("/mnt"),"completed unmount");native();puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(errno==EIO||errno==EUCLEAN||errno==EOPNOTSUPP,"injected failure refuses mount");cut();
#elif defined(MFT_INIT_REFUSE) || defined(MFT_INIT_ALLOCATE_REFUSE)
 #ifdef MFT_INIT_ALLOCATE_REFUSE
 const char *opt="experimental_mft_allocate";
 #else
 const char *opt="experimental_mft_init";
 #endif
 errno=0;ck(mount("/dev/vda","/mnt","rustntfs",0,opt)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP||errno==EIO||errno==EINVAL),"unsupported spare initialization refuses without mounting");stop(1);
#elif defined(MFT_INIT_CONFLICT)
 errno=0;ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init,experimental_mft_init")<0&&errno==EINVAL,"journal creation and MFT growth must be separate mounts");stop(1);
#elif defined(MFT_INIT_FALLBACK_REFUSE)
 errno=0;ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0,"ordinary RO must not use mirror fallback");
 errno=0;ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"mirror candidate without pending MFT recovery refuses");stop(1);
#elif defined(MFT_INIT_RUST_ALLOC) || defined(MFT_INIT_ALLOCATE_RUST_ALLOC)
 struct statfs before,after;ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"pre-growth mount");ck(!statfs("/mnt",&before),"old MFT count");ck(!umount("/mnt"),"pre-growth unmount");
 #ifdef MFT_INIT_ALLOCATE_RUST_ALLOC
 const char *growth="experimental_mft_allocate";
 #else
 const char *growth="experimental_mft_init";
 #endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,growth),"growth mount for allocation");ck(!statfs("/mnt",&after)&&after.f_files>before.f_files,"new count before exposing root");
 int high=0;char path[96]={0};for(unsigned i=0;i<100&&!high;i++){snprintf(path,sizeof(path),"/mnt/sandbox/probe-%03u",i);int fd=open(path,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"Rust allocation in grown mount");struct stat st;ck(!fstat(fd,&st),"new Rust inode");
  if(st.st_ino>=before.f_files&&st.st_ino<after.f_files){const char value[]="new MFT slot";ck(write(fd,value,sizeof(value)-1)==sizeof(value)-1&&!fsync(fd),"data written to new MFT slot");printf("MFT_INIT_RUST_ALLOC ino=%llu old=%llu new=%llu\n",(unsigned long long)st.st_ino,(unsigned long long)before.f_files,(unsigned long long)after.f_files);high=1;}
  close(fd);}
 ck(high,"Rust allocated newly initialized FILE in same mount");ck(!umount("/mnt"),"Rust grown allocation unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock remount after Rust allocation");int fd=open(path,O_RDONLY);char buf[32];ck(fd>=0&&read(fd,buf,sizeof(buf))==12&&!memcmp(buf,"new MFT slot",12),"stock reads newly allocated FILE");close(fd);ck(!umount("/mnt"),"stock unmount");stop(1);
#elif defined(MFT_INIT_NATIVE_ALLOC) || defined(MFT_INIT_ALLOCATE_NATIVE_ALLOC)
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock RW verification clone");verify();
 #ifdef MFT_INIT_ALLOCATE_NATIVE_ALLOC
 const ino_t old_count=76,new_count=80;
 #else
 const ino_t old_count=68,new_count=72;
 #endif
 int high=0;for(int i=0;i<100&&!high;i++){char path[64];snprintf(path,sizeof(path),"/mnt/probe-%03d",i);int fd=open(path,O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"stock file allocation");struct stat st;ck(!fstat(fd,&st),"new native inode stat");if(st.st_ino>=old_count&&st.st_ino<new_count){printf("MFT_INIT_NATIVE_ALLOC ino=%llu\n",(unsigned long long)st.st_ino);high=1;}close(fd);}
 ck(high,"stock used newly initialized slot");sync();ck(!umount("/mnt"),"stock allocation unmount");stop(1);
#else
#error test mode required
#endif
}
