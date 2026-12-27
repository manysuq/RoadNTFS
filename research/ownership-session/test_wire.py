#!/usr/bin/env python3
"""Compare the actual kernel C encoder/selector with an independent Python
encoder across ordinary alternating, replicated session openings, decisions,
checkpoints and closes. No QEMU or device; the only storage is a C byte array."""
import ctypes as C,os,tempfile,subprocess as sp,random,struct
from pathlib import Path
import session_gate as sg
PRE=r'''
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
typedef unsigned char u8;typedef uint32_t u32;typedef uint64_t u64;
#define B 4096u
#define RMASK 512u
#define LIMIT_EPOCH 1000000ULL
#define SWAP_CTL (0ULL)
#define GFP_NOFS 0
#define kvcalloc(n,s,f) calloc(n,s)
#define kvfree(p) free(p)
static unsigned char swap_cookie[32];static struct super_block{int n;} sb;
static struct typed_work{u8 a[B],b[B];} work;
static unsigned char storage[8*B];
static int rntfs_read_disk(struct super_block *s,u64 p,u8 *v,size_t n){(void)s;if(p+n>sizeof(storage))return -EIO;memcpy(v,storage+p,n);return 0;}
static int rntfs_write_disk_raw(struct super_block *s,u64 p,const u8 *v,size_t n){(void)s;if(p+n>sizeof(storage))return -EIO;memcpy(storage+p,v,n);return 0;}
static int fence(struct super_block *s){(void)s;return 0;}
static void put_unaligned_le64(u64 x,u8 *p){for(int i=0;i<8;i++){p[i]=x;x>>=8;}}
static void put_unaligned_le32(u32 x,u8 *p){for(int i=0;i<4;i++){p[i]=x;x>>=8;}}
static u64 get_unaligned_le64(const u8 *p){u64 x=0;for(int i=7;i>=0;i--)x=(x<<8)|p[i];return x;}
static u32 get_unaligned_le32(const u8 *p){u32 x=0;for(int i=3;i>=0;i--)x=(x<<8)|p[i];return x;}
static u32 crc_table[256];
static u32 typed_crc(const u8*p,size_t n){u32 c=~0u;while(n--)c=crc_table[(c^*p++)&255]^(c>>8);return ~c;}
static const void*memchr_inv(const void *p,int v,size_t n){const u8 *q=p;for(size_t i=0;i<n;i++)if(q[i]!=(u8)v)return q+i;return NULL;}
'''
POST=r'''
void reset(const u8*c){memset(storage,0,sizeof(storage));memcpy(swap_cookie,c,32);
 for(unsigned i=0;i<256;i++){u32 x=i;for(int j=0;j<8;j++)x=(x>>1)^((0u-(x&1))&0xedb88320u);crc_table[i]=x;}}
int put(int head,u64 serial,u64 gen,u32 sum,const u8 *prior,const u8 *next){
 struct ss_rec r={.serial=serial,.gen=gen,.sum=sum};memcpy(r.prior,prior,RMASK);memcpy(r.next,next,RMASK);
 return ss_publish(&sb,&work,head,&r);}
int get(int head,u8 *page){
 struct ss_rec r={0};int rc=ss_select(&sb,&work,head,&r);if(rc)return rc;
 rc=ss_replicate(&sb,&work,head,&r);if(rc)return rc;ss_wire(page,head,&r);return 0;}
'''
def main():
    with tempfile.TemporaryDirectory() as n:
        t=Path(n);src=t/'x.c';out=t/'libwire.so'
        src.write_text(PRE+(sg.HERE/'session_wire.h').read_text()+POST)
        sp.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror','-std=c11',src,'-o',out],check=True)
        l=C.CDLL(str(out));ptr=C.c_void_p
        l.reset.argtypes=[ptr];l.put.argtypes=[C.c_int,C.c_uint64,C.c_uint64,C.c_uint32,ptr,ptr];l.get.argtypes=[C.c_int,ptr]
        cookie=bytes(range(32));empty=bytes(512);output=C.create_string_buffer(4096);checks=0
        def put(h,s,g,tag,before,after):
            nonlocal checks
            want=sg.wire(cookie,h,s,g,tag,before,after);assert l.put(h,s,g,tag,before,after)==0
            assert l.get(h,output)==0 and output.raw==want
            checks+=1;return 0 if not g else struct.unpack_from('<I',want,4092)[0]
        for seed in range(32):
            rng=random.Random(seed);l.reset(cookie);g=serial=0;mask=empty
            tag=put(0,0,0,0,empty,empty);put(1,0,0,0,empty,empty)
            for cycle in range(8):
                serial+=1;put(1,serial,g,tag,empty,mask)
                for _ in range((seed+cycle)%6):
                    old=mask;m=bytearray(mask)
                    for i in rng.sample(range(4096),3):m[i//8]^=1<<(i%8)
                    mask=bytes(m);g+=1;tag=put(0,serial,g,rng.getrandbits(32),old,mask)
                serial+=1;put(1,serial,g,tag,empty,mask)
        print(f'SESSION_WIRE_POSITIVE_PASS {checks} complete kernel C publications and selections match independent Python bytes')
if __name__=='__main__':main()
