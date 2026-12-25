/* SPDX-License-Identifier: GPL-2.0-only */
/* Native libntfs-3g directory creation on a private regular fixture only. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <time.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/inode.h>
int main(int argc,char **argv){
 struct stat st;if(argc!=2||getuid()==0||lstat(argv[1],&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1)return 2;
 char *p=realpath(argv[1],NULL);if(!p||!strstr(p,"/tmp/mft-init-rust-seed-")||strcmp(strrchr(p,'/'),"/volume.img")){free(p);return 2;}
 ntfs_volume *v=ntfs_mount(p,NTFS_MNT_EXCLUSIVE);free(p);if(!v){perror("native image open");return 1;}
 ntfs_inode *root=ntfs_pathname_to_inode(v,NULL,"/");if(!root){ntfs_umount(v,0);return 1;}
 ntfschar name[7];for(int i=0;i<7;i++)name[i]=cpu_to_le16((unsigned char)"sandbox"[i]);
 ntfs_inode *dir=ntfs_create(root,cpu_to_le32(0x101),name,7,S_IFDIR);if(!dir){perror("native directory create");ntfs_inode_close(root);ntfs_umount(v,0);return 1;}
 int rc=ntfs_inode_close(dir);if(ntfs_inode_close(root))rc=1;if(ntfs_umount(v,0))rc=1;return rc!=0;
}
