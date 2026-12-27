# SPDX-License-Identifier: GPL-2.0-only
"""Independent ordinary format oracle; compares complete 88KiB registered control,
including both marker replicas, both bodies, overlap OLD, and irrelevant slot tail."""
import struct,binascii
B=4096
def crc(data):return binascii.crc32(data)&0xffffffff
def marker(cookie,state,seq,tx,digest=0):
    p=bytearray(B);p[:8]=b'RNP2FX01';p[8:40]=cookie
    struct.pack_into('<IIQQI',p,40,1,state,seq,tx,digest);struct.pack_into('<I',p,B-4,crc(p[:-4]));return bytes(p)
def make(f,initial,edits):
    m=bytearray(22*B);m[:2*B]=marker(f['cookie'],0,0,0)*2
    data=bytearray(initial);seq=0;tx=0;want=[]
    def select(state,digest=0):
        nonlocal seq
        seq+=1;at=seq%2*2*B;m[at:at+2*B]=marker(f['cookie'],state,seq,tx,digest)*2
    for group in edits:
        select(1)
        for start,count in group:
            tx+=1;v=start//B;at=v*B;n=(start+count+ B-1)//B-v
            old=data[at:at+n*B];new=bytearray(old)
            for x in range(start,start+count):new[x-at]=((x%B)*23+(x//B)*19+tx*7)&255
            h=bytearray(B);h[:8]=b'RNP2FD01';h[8:40]=f['cookie']
            struct.pack_into('<IIQQQQH',h,40,6,2,seq+1,tx,0,f['ids'][0],1)
            struct.pack_into('<IQQ',h,84,n,at,n*B)
            for i in range(n):
                b=i*B;struct.pack_into('<QII',h,112+i*16,f['ranges'][0]+at+b,crc(old[b:b+B]),crc(new[b:b+B]))
            full=h+old+new;q=(4+9*(tx%2))*B;m[q:q+len(full)]=full
            select(2,crc(full));data[at:at+n*B]=new
        select(3);want.append(bytes(m))
    return want
