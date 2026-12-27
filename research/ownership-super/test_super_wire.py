#!/usr/bin/env python3
"""C/Python parity on complete ordinary header, manifest and checkpoint
publications, including skipped native epochs, with all I/O in RAM."""
import ctypes as C,tempfile,subprocess as sp,random,struct
from pathlib import Path
import super_gate as sg
import test_wire as prev
def main():
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);src=t/'x.c';out=t/'lib.so'
        pre=prev.PRE.replace('8*B','12*B')
        post=r'''
void reset(const u8*c){memset(storage,0,sizeof(storage));memcpy(swap_cookie,c,32);
 for(unsigned i=0;i<256;i++){u32 x=i;for(int j=0;j<8;j++)x=(x>>1)^((0u-(x&1))&0xedb88320u);crc_table[i]=x;}}
int put(unsigned int h,const u8 *record,u8 *result){
 struct ss_rec r={0},ret={0};u8 tmp[B];u64 v=get_unaligned_le64(record+(h?40:48));
 int rc=ss_decode(record,tmp,h,(v%2)*2,&r);if(rc!=1)return -1;
 rc=ss_publish(&sb,&work,h,&r);if(rc)return rc;rc=ss_select(&sb,&work,h,&ret);if(rc)return rc;
 rc=ss_replicate(&sb,&work,h,&ret);if(rc)return rc;ss_wire(result,h,&ret);return 0;}
'''
        src.write_text(pre+sg.super_wire((sg.sg.HERE/'session_wire.h').read_text())+post)
        sp.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror','-std=c11',src,'-o',out],check=True)
        l=C.CDLL(str(out));ptr=C.c_void_p;l.reset.argtypes=[ptr];l.put.argtypes=[C.c_uint,ptr,ptr]
        cookie=bytes(range(32));buf=C.create_string_buffer(4096);zero=bytes(512);checks=0
        def put(k,g,record):
            nonlocal checks
            assert l.put(k,record,buf)==0 and buf.raw==record;checks+=1
            return 0 if not g else struct.unpack_from('<I',record,4092)[0]
        for i in range(32):
            rng=random.Random(i);l.reset(cookie);g=h=cv=base=home_tag=prev_tag=0;mask=basemask=zero
            for kind in (0,1,2):put(kind,0,sg.wire(cookie,kind,0,0))
            for sess in range(6):
                h+=1;put(1,g,sg.wire(cookie,1,h,g,prev_tag,after=mask))
                for j in range((sess+i)%7):
                    prior=mask;m=bytearray(mask)
                    for pg in rng.sample(range(4096),3):m[pg//8]^=1<<(pg%8)
                    mask=bytes(m);g+=1
                    prev_tag=put(0,g,sg.wire(cookie,0,h,g,rng.getrandbits(32),prior,mask,base_epoch=base,base_serial=cv,base_tag=home_tag,
                                               prev=prev_tag,whole=rng.getrandbits(32),base_mask=basemask))
                    if (i+j)%3==0:
                        cv+=1;put(2,g,sg.wire(cookie,2,cv,g,prev_tag,after=mask));base=g;basemask=mask;home_tag=prev_tag
                if g>base:
                    cv+=1;put(2,g,sg.wire(cookie,2,cv,g,prev_tag,after=mask));base=g;basemask=mask;home_tag=prev_tag
                h+=1;put(1,g,sg.wire(cookie,1,h,g,prev_tag,after=mask))
        print(f'SUPER_WIRE_POSITIVE_PASS {checks} complete kernel C publications/selections, independent Python bytes')
if __name__=='__main__':main()
