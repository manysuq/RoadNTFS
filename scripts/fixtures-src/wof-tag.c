/* SPDX-License-Identifier: GPL-2.0-only */
/* Native libntfs-3g reparse index creation, synthetic regular image only. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <sys/stat.h>
#include <unistd.h>
#include <time.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/inode.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/reparse.h>
int main(int argc,char **argv){
 struct stat st;if(argc!=3||getuid()==0||lstat(argv[1],&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1)return 2;
 char *p=realpath(argv[1],NULL);if(!p||!strstr(p,"/tmp/wof-fixture-")||strcmp(strrchr(p,'/'),"/volume.img")){free(p);return 2;}
 char *end=NULL;long alg=strtol(argv[2],&end,10);if(!end||*end||alg<0||alg>3){free(p);return 2;}
 ntfs_volume *v=ntfs_mount(p,NTFS_MNT_EXCLUSIVE);free(p);if(!v){perror("native image open");return 1;}
 ntfs_inode *ni=ntfs_pathname_to_inode(v,NULL,"/wof.bin");if(!ni){ntfs_umount(v,0);return 1;}
 unsigned char rp[28]={0x17,0,0,0x80,20,0,0,0,1,0,0,0,2,0,0,0,1,0,0,0,(unsigned char)alg,0,0,0,0,0,0,0};
 int rc=ntfs_set_ntfs_reparse_data(ni,(const char*)rp,sizeof(rp),0);if(rc)perror("native WOF tag installation");if(ntfs_inode_close(ni))rc=1;if(ntfs_umount(v,0))rc=1;return rc!=0;
}
