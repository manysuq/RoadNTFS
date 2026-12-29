#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read only pinned public tiny reference; compare hypothetical record bytes in RAM."""
import argparse,hashlib,json,struct,subprocess,zipfile
from pathlib import Path
SHA="b39098444d6114610f414d6a5318c850bb30b98d56de2673f427377352cd1ac7"
IMAGE_SHA="cf7a3993f2a0c20536c00c7635fefd0c0698f460f375f4ed5265cca31f565eb2"
def u(b,o,f): return struct.unpack_from("<"+f,b,o)[0]
def decode(raw):
    assert len(raw)==1024 and raw[:4]==b"FILE"
    o,n=struct.unpack_from("<HH",raw,4)
    assert n==3 and o>=48 and o+6<=u(raw,20,"H")
    tag=u(raw,o,"H"); assert tag not in(0,65535)
    r=bytearray(raw)
    for i,end in enumerate((510,1022)):
        assert u(r,end,"H")==tag
        r[end:end+2]=r[o+2+2*i:o+4+2*i]
    return bytes(r)
def attrs(r):
    p=u(r,20,"H");end=u(r,24,"I")
    while p+4<=end:
        k=u(r,p,"I")
        if k==0xffffffff:
            assert end-p in (4,8);return
        l=u(r,p+4,"I");assert l>=24 and l%8==0 and p+l<=end
        yield p,k,r[p:p+l];p+=l
    raise AssertionError("no end")
def first_map(r):
    a=[a for _,k,a in attrs(r) if k==0x80 and not a[9]]
    assert len(a)==1 and a[0][8]==1
    a=a[0];o=u(a,32,"H");h=a[o];nl=h&15;ol=h>>4
    assert nl and ol
    n=int.from_bytes(a[o+1:o+1+nl],"little")
    lcn=int.from_bytes(a[o+1+nl:o+1+nl+ol],"little",signed=True)
    return lcn,n
def sha(x):return hashlib.sha256(x).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path);p.add_argument("trace",type=Path)
    a=p.parse_args()
    zbytes=a.archive.read_bytes();assert sha(zbytes)==SHA
    with zipfile.ZipFile(a.archive) as z: image=z.read("SampleTinyNtfsVolume/partition.dd")
    assert sha(image)==IMAGE_SHA
    sector=u(image,11,"H");cluster=sector*image[13];rs=struct.unpack_from("<b",image,64)[0]*cluster
    assert (sector,cluster,rs)==(512,512,1024)
    m,mr=(u(image,q,"Q")*cluster for q in (48,56))
    primary=image[m:m+4096];mirror=image[mr:mr+4096]
    assert primary==mirror
    for i in range(4):assert u(decode(primary[i*1024:(i+1)*1024]),44,"I")==i
    assert first_map(decode(primary[:1024]))[0]==m//cluster
    assert first_map(decode(primary[:1024]))[1]>=8
    assert first_map(decode(primary[1024:2048]))==(mr//cluster,8)
    base=primary[3072:4096];d=decode(base)
    [q]=[(x,a) for x,k,a in attrs(d) if k==0x70]
    pos,arg=q
    off=u(arg,20,"H");assert u(arg,16,"I")==12 and arg[off+8:off+12]==bytes([3,1,0,0])
    flag=pos+off+10;usa=u(base,4,"H");tag=u(base,usa,"H")
    # Independent byte oracle for field away from either trailer; all USA
    # replacement words and all other bytes must be preserved exactly.
    assert flag+2!=510 and flag not in (510,511,1022,1023)
    want=bytearray(primary)
    struct.pack_into("<H",want,3072+flag,1)
    for t in (usa,510,1022):struct.pack_into("<H",want,3072+t,tag+1)
    want_dirty=bytes(want)
    struct.pack_into("<H",want,3072+flag,0)
    for t in (usa,510,1022):struct.pack_into("<H",want,3072+t,tag+2)
    want_clean=bytes(want)
    out=subprocess.run([str(a.trace.resolve())],input=primary+mirror,check=True,stdout=subprocess.PIPE).stdout
    assert out==want_dirty+want_clean and len(out)==8192
    assert u(decode(out[3072:4096]),flag,"H")==1
    assert u(decode(out[7168:8192]),flag,"H")==0
    assert a.archive.read_bytes()==zbytes
    print(json.dumps({"reference":"Joakim Schicht tiny synthetic NTFS sample (512-byte clusters; wire check only)",
      "archive_sha256":SHA,"partition_sha256":IMAGE_SHA,"mft_first_extent":first_map(decode(primary[:1024])),
      "mirror_first_extent":first_map(decode(primary[1024:2048])),"native_pair_equal":True,
      "volume_flags_record_offset":flag,"usa_tags":[tag,tag+1,tag+2],
      "exact_compared_candidate_bytes":len(out),"storage_mutations":0,"archive_unchanged":True},indent=2))
if __name__=="__main__":main()
