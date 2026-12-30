/* SPDX-License-Identifier: GPL-2.0-only
 * Native userspace allocation of directories/files on one fresh regular
 * synthetic 128MiB image. No Linux filesystem mount or block device. */
#define _FILE_OFFSET_BITS 64
#include <sys/types.h>
#include <sys/stat.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <errno.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/inode.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/unistr.h>

static void check(int ok,const char *why){
    if(!ok){perror(why);exit(1);}
}
static ntfs_inode *create(ntfs_inode *dir,const char *name,mode_t type){
    ntfschar *ucs=NULL;int n=ntfs_mbstoucs(name,&ucs);check(n>0&&n<=255,"encode filename");
    ntfs_inode *ni=ntfs_create(dir,const_cpu_to_le32(0),ucs,(u8)n,type);free(ucs);
    check(ni!=NULL,"ntfs_create");return ni;
}
static void populate(ntfs_inode *root,ntfs_inode *dir,const char *target){
    for(unsigned i=0;i<12;i++){
        char name[64];int n=snprintf(name,sizeof(name),"entry-%02u-allocated-index-filler",i);
        check(n>0&&(unsigned)n<sizeof(name),"filler name");
        ntfs_inode *f=create(dir,name,S_IFREG);
        check(ntfs_inode_close_in_dir(f,dir)==0,"close filler");
    }
    ntfs_inode *f=create(dir,target,S_IFREG);
    check(ntfs_inode_close_in_dir(f,dir)==0,"close target");
    check(ntfs_inode_close_in_dir(dir,root)==0,"close directory");
}
int main(int argc,char **argv){
    struct stat s;
    if(argc!=3||(strcmp(argv[2],"parents-first")&&strcmp(argv[2],"interleaved"))||getuid()==0||lstat(argv[1],&s)||!S_ISREG(s.st_mode)||s.st_nlink!=1||s.st_size!=128LL*1024*1024){
        fprintf(stderr,"new unprivileged 128MiB regular synthetic image required\n");return 2;
    }
    ntfs_volume *v=ntfs_mount(argv[1],NTFS_MNT_EXCLUSIVE);
    check(v!=NULL,"userspace ntfs volume");
    ntfs_inode *root=ntfs_inode_open(v,FILE_root);check(root!=NULL,"open root");
    ntfs_inode *a=create(root,"cohort-A",S_IFDIR),*b=NULL;
    if(!strcmp(argv[2],"parents-first"))b=create(root,"cohort-B",S_IFDIR);
    populate(root,a,"zz-target-A.bin");
    if(!b)b=create(root,"cohort-B",S_IFDIR);
    populate(root,b,"zz-target-B.bin");
    check(ntfs_inode_close(root)==0,"close root");check(ntfs_umount(v,FALSE)==0,"close userspace volume");
    return 0;
}
