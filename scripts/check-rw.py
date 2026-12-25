#!/usr/bin/env python3
"""Verify *every byte* of a synthetic overwrite experiment, independently
of the Rust parser, using ntfscat/ntfscluster. Read-only host-side checks."""
import hashlib
import pathlib
import re
import subprocess as sp
import sys
BLK=4096
BATCH=128*1024

def payload(seed,n):
    return bytes((seed+i*17+(i>>7))%251 for i in range(n))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def cat(image,name):
    return sp.check_output(["ntfscat",str(image),"/"+name])

def mapping(image,name):
    lines=sp.check_output(["ntfscluster","-F","/"+name,str(image)],text=True)
    # This fixture has only an unnamed nonresident $DATA attribute.
    groups=re.findall(r"^\s*(\d+)\s+(-?\d+)\s+(\d+)\s*$",lines,re.M)
    return [(int(v)*BLK,int(l)*BLK,int(n)*BLK) for v,l,n in groups]

def expected_files(seed):
    bench=bytearray(cat(seed,"bench.bin"))
    frag=bytearray(cat(seed,"fragment.bin"))
    assert len(bench)==64*1024*1024 and len(frag)==3*BATCH
    def put(buf,off,n,seed):
        buf[off:off+n]=payload(seed,n)
    put(bench,0,BLK,71)
    bench[2*BLK+3:2*BLK+40]=payload(71,BLK)[100:137]
    put(bench,BLK-7,21,77)
    put(bench,3*BLK+123,37,119)
    put(bench,1024*1024,BATCH,99)
    put(bench,len(bench)-BLK,BLK,241)
    put(bench,len(bench)-19,19,157)
    for i in range(3): put(frag,i*BATCH,BATCH,201+i*13)
    for rep in range(3):
        for i in range(32):
            put(bench,8*1024*1024+i*BATCH,BATCH,rep*43+i*7)
        rng=0x5ca1ab1e
        for i in range(128):
            rng=(rng*1664525+1013904223)&0xffffffff
            put(bench,(rng%16384)*BLK,BLK,rep*43+i*7)
    for worker in range(2):
        for i in range(32):
            put(bench,24*1024*1024+worker*BATCH+i*BLK+13,37,93+worker*29+i*3)
    return {"bench.bin":bench,"fragment.bin":frag}

def verify(seed,rust,native):
    for p in (seed,rust,native):
        if p.is_symlink() or not p.is_file():
            raise ValueError("Only regular synthetic image files")
    expected=expected_files(seed)
    # Overlay the expected bytes onto the *independently* reported runlists
    # of the unmodified stock seed. Result must equal entire Rust-written disk.
    raw=bytearray(seed.read_bytes())
    for name,payload in expected.items():
        assert cat(rust,name)==payload
        assert cat(native,name)==payload
        covered=0
        for off,disk,n in mapping(seed,name):
            assert off==covered and disk>=BLK and disk+n<=len(raw)
            raw[disk:disk+n]=payload[off:off+n]
            covered+=n
        assert covered==len(payload)
        print(name,digest(payload))
    got=rust.read_bytes()
    assert got==raw, "Unexpected mutation outside independent expected file blocks"
    print("Every byte of the Rust volume matches independently constructed expected image.")
    print("Verified unchanged NTFS metadata, bitmap, journal and untargeted payload.")

def verify_special(seed,modified,name,updates):
    expected=bytearray(cat(seed,name))
    for pos,n,code in updates:
        assert pos+n<=len(expected)
        expected[pos:pos+n]=payload(code,n)
    assert cat(modified,name)==expected
    raw=bytearray(seed.read_bytes())
    covered=0
    for off,disk,n in mapping(seed,name):
        assert off==covered
        actual=min(n,max(0,len(expected)-off))
        if disk<0:
            assert not any(expected[off:off+actual])
        else:
            assert disk>=BLK and disk+n<=len(raw)
            raw[disk:disk+actual]=expected[off:off+actual]
        covered+=n
    assert covered>=len(expected)
    assert raw==modified.read_bytes(), "Sparse hole/slack/metadata mutated"
    print("Verified every byte, including unchanged holes/slack/metadata:",name,digest(expected))

if __name__=="__main__":
    if len(sys.argv)!=8: raise SystemExit("usage: check-rw.py seed.img rust.img native.img sparse-seed.img sparse-modified.img tail-seed.img tail-modified.img")
    paths=list(map(pathlib.Path,sys.argv[1:]))
    verify(*paths[:3])
    verify_special(paths[3],paths[4],"sparse.bin",[(13,37,151),(1024*1024+7,19,77)])
    verify_special(paths[5],paths[6],"large.bin",[(255123-13,13,201)])
