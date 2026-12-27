#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/inode.h>
#include <ntfs-3g/attrib.h>
int main(int argc,char **argv){
 struct stat st; char *p;
 if(argc!=2||getuid()==0||lstat(argv[1],&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1||st.st_size!=32*1024*1024)return 2;
 p=realpath(argv[1],NULL);if(!p||!strstr(p,"/tmp/arena-sparse-seed-")||strcmp(strrchr(p,'/'),"/volume.img"))return 2;
 ntfs_volume *v=ntfs_mount(p,NTFS_MNT_EXCLUSIVE);if(!v){perror("open ordinary image");return 1;}free(p);
 ntfs_inode *ino=ntfs_pathname_to_inode(v,NULL,"/sparse.bin");if(!ino)return 1;
 ntfs_attr *a=ntfs_attr_open(ino,AT_DATA,AT_UNNAMED,0);if(!a)return 1;
 if(ntfs_attr_truncate(a,4*1024*1024))return 1;
 for(int i=0;i<4;i++){if(ntfs_attr_pwrite(a,(int64_t)i*1024*1024,1,"X")!=1){perror("pwrite");return 1;}}
 ntfs_attr_close(a);if(ntfs_inode_close(ino))return 1;return ntfs_umount(v,0)!=0;
}
