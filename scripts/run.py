#!/usr/bin/env python3
"""Build and run real guest tests. All writable storage is newly created here.
Never runs guest PID 1 binaries or loads modules on the host."""
import argparse
import collections
import gzip
import hashlib
import pathlib
import os
import re
import shutil
import statistics
import struct
import subprocess as sp
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
IMAGES = ROOT / "images"
TMP = ROOT / "tmp"
GOOD = ("good.img", "bad-boot.img", "bad-usa.img", "bad-run.img", "bad-dirty.img")
PAYLOAD = {"hello.txt": b"Hello from the Rust NTFS kernel driver!\n",
           "large.bin": bytes((i*37 + (i>>9) + 13) % 251 for i in range(255123)),
           "unicode.txt": "Привет, NTFS!\n".encode()}
SPARSE_SHA = "bc860c693cb558a70a35000a6255454e843f4c65359416c559221dbe6db710c7"
KVER = os.uname().release
KERNEL = pathlib.Path(os.environ.get("RNTFS_KERNEL_IMAGE", "/boot/vmlinuz-linux"))
# Explicit new-format disposable guest variants, no generic path/device access.
SHADOW_MODES=("options","multi-options","clean","clean-fused","clean-wide","clean-partial","disjoint","stand-cut","stand-tail-fail","stand-flush-fail","stand-warm","fused-cut","fused-multi-cut","fused-partial-cut","fused-multi-partial-cut","fused-payload-fail","fused-firstflush-fail","fused-tail-fail","fused-cert-fail","fused-secondflush-fail","fused-warm","wrap","recover-two","recover-three","recover-multi-three","recover-partial-three","recover-multi-partial-three","recover-wrap","reject-v1","reject-v2","reject-required")
SHADOW_CUTS=("stand-cut","stand-tail-fail","stand-flush-fail","fused-cut","fused-multi-cut","fused-partial-cut","fused-multi-partial-cut","fused-payload-fail","fused-firstflush-fail","fused-tail-fail","fused-cert-fail","fused-secondflush-fail","wrap")
SHADOW_FAULTS=("stand-tail-fail","stand-flush-fail","stand-warm","fused-payload-fail","fused-firstflush-fail","fused-tail-fail","fused-cert-fail","fused-secondflush-fail","fused-warm")
SHADOW_NATIVE=("options","multi-options","clean","clean-fused","clean-wide","clean-partial","disjoint","stand-warm","fused-warm","recover-two","recover-three","recover-multi-three","recover-partial-three","recover-multi-partial-three","recover-wrap")
SHADOW_MODES+=("async-options","async-clean","async-clean-wide","async-clean-partial","async-cut","async-tail-fail","async-warm","async-disjoint")
SHADOW_CUTS+=("async-cut","async-tail-fail")
SHADOW_FAULTS+=("async-tail-fail","async-warm")
SHADOW_NATIVE+=("async-options","async-clean","async-clean-wide","async-clean-partial","async-warm","async-disjoint")
SHADOW_BENCH_MODES=("adaptive","shadow","shadowfuse","native")
SHADOW_BENCH_WORKS=("small","wide8","partial","serial","walk")
SHADOW_BENCH_KINDS=tuple(prefix+m+"-"+w for prefix in ("packed-shadow-bench-","packed-shadow-dsync-") for m in SHADOW_BENCH_MODES for w in SHADOW_BENCH_WORKS)
TUNED_BENCH_MODES=("refadaptive","refshadowfuse","adaptive","shadow","shadowfuse","shadowasync","native")
TUNED_BENCH_KINDS=tuple("packed-tuned-dsync-"+m+"-"+w for m in TUNED_BENCH_MODES for w in SHADOW_BENCH_WORKS)
TUNED_REFERENCE_KINDS=tuple("packed-tuned-dsync-"+m+"-"+w for m in ("refadaptive","refshadowfuse") for w in SHADOW_BENCH_WORKS)



def run(*a, **kwargs):
    return sp.run([str(x) for x in a], check=True, **kwargs)

def regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise RuntimeError(f"Refusing non-private regular file: {path}")
    return path

def exclusive(path, data=None, size=None):
    with path.open("xb") as f:
        if data is not None:
            f.write(data)
        if size is not None:
            f.truncate(size)

def format_image(path, size):
    exclusive(path,size=size)
    run("mkntfs","-F","-Q","-s","512","-c","4096","-L","RNTFS_TEST",regular(path))

def sha(path):
    with regular(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def attr(record, kind):
    pos = struct.unpack_from("<H", record, 20)[0]
    while pos+8 <= len(record):
        t,n = struct.unpack_from("<II",record,pos)
        if t==0xffffffff:
            break
        if n<24 or pos+n>len(record):
            raise RuntimeError("Unexpected generated MFT attribute")
        if t==kind:
            return pos
        pos+=n
    raise RuntimeError(f"Generated record lacks attr {kind:x}")

def simple():
    names = [IMAGES/n for n in GOOD + tuple(PAYLOAD)]
    if all(p.exists() for p in names):
        for p in names:
            regular(p)
        return
    if any(p.exists() for p in names):
        raise RuntimeError("Incomplete simple fixture set; use a fresh checkout")
    with tempfile.TemporaryDirectory(prefix="simple-",dir=TMP) as d:
        d=pathlib.Path(d)
        good=d/"good.img"
        format_image(good,32*1024**2)
        for name,data in PAYLOAD.items():
            exclusive(d/name,data=data)
            dest="/Привет.txt" if name=="unicode.txt" else "/"+name
            run("ntfscp","-f",regular(good),d/name,dest)
        raw=bytearray(good.read_bytes())
        sector=struct.unpack_from("<H",raw,11)[0]
        cluster=sector*raw[13]
        mft=struct.unpack_from("<Q",raw,48)[0]*cluster
        rs=struct.unpack_from("<b",raw,64)[0]
        record_size=(1<<-rs) if rs<0 else rs*cluster
        assert sector==512 and record_size>=512
        rec=raw[mft:mft+record_size]
        assert rec[:4]==b"FILE"
        run_attr=attr(rec,0x80)
        run_off=struct.unpack_from("<H",rec,run_attr+32)[0]
        record3=mft+3*record_size
        rec3=raw[record3:record3+record_size]
        assert rec3[:4]==b"FILE"
        vi=attr(rec3,0x70)
        value_off=struct.unpack_from("<H",rec3,vi+20)[0]
        mutations = {"bad-boot.img":(3,b"BADFS"),
                     "bad-usa.img":(mft+sector-2,bytes([raw[mft+sector-2]^0xff])),
                     "bad-run.img":(mft+run_attr+run_off,b"\x10"),
                     "bad-dirty.img":(record3+vi+value_off+10,b"\x01")}
        for name,(offset,data) in mutations.items():
            bad=bytearray(raw)
            bad[offset:offset+len(data)]=data
            exclusive(d/name,data=bad)
        for p in names:
            # No overwrite: hard link temporary private file and unlink origin.
            os.link(d/p.name,p)
            (d/p.name).unlink()

def get_native(dst):
    base=pathlib.Path("/lib/modules")/KVER/"kernel/fs/ntfs3"
    for suffix in ("",".zst",".xz",".gz"):
        src=base/("ntfs3.ko"+suffix)
        if src.is_file():
            if suffix:
                cmd={".zst":"zstd",".xz":"xz",".gz":"gzip"}[suffix]
                with dst.open("xb") as f:
                    run(cmd,"-dc",src,stdout=f)
            else:
                shutil.copyfile(src,dst)
            return
    raise RuntimeError("Need stock ntfs3 module for this kernel")

def initramfs(kind, guest, old_module=None):
    root=guest/"root"
    root.mkdir()
    source="mft-count" if kind in ("mft-count-old","mft-count-rw") else "index-geometry" if kind=="index-geometry-rw" else "metadata" if kind=="metadata-rw" else "hardlinks-prepare" if kind=="hardlinks-link" else "statfs" if kind in ("statfs-rw","statfs-geometry") else "streams" if kind=="streams-rw" else "large-runs" if kind=="large-runs-rw" else "dirlist" if kind=="dirlist-rw-refuse" else ("sector" if kind=="sector-rw-refuse" else ("mftlist" if kind=="mftlist-rw-refuse" else ("fault" if kind=="faultpart" else ("journal" if kind.startswith("journal-") else ("resident" if kind.startswith("resident-") else ("create" if kind.startswith("create-") else ("resize" if kind.startswith("resize-") else kind)))))))
    extra=["-DRNTFS_FAULT_PARTIAL=1"] if kind=="faultpart" else (["-DMFTLIST_RW_REFUSE=1"] if kind=="mftlist-rw-refuse" else [])
    if kind=="sector-rw-refuse":extra.append("-DSECTOR_RW_REFUSE=1")
    if kind=="hardlinks-link":extra.append("-DHARDLINK_ADD=1")
    if kind=="statfs-rw":extra.append("-DSTATFS_RW=1")
    if kind=="statfs-geometry":extra.append("-DSTATFS_GEOMETRY=1")
    if kind=="mft-count-old":extra.append("-DMFT_COUNT_OLD=1")
    if kind=="mft-count-rw":extra.append("-DMFT_COUNT_RW=1")
    if kind=="index-geometry-rw":extra.append("-DINDEX_GEOMETRY_RW=1")
    if kind=="metadata-rw":extra.append("-DMETADATA_RW=1")
    if kind=="streams-rw":extra.append("-DSTREAMS_RW=1")
    if kind=="large-runs-rw":extra.append("-DLARGE_RUNS_RW=1")
    if kind=="dirlist-rw-refuse":extra.append("-DDIRLIST_RW_REFUSE=1")
    if kind in tuple("multiowner-bench-"+m for m in ("v3","group","bundle","native")):
        source="epoch_multi_bench"
        extra.append("-DMB_"+kind.removeprefix("multiowner-bench-").upper()+"=1")
    if kind in tuple("epoch-bench-"+m for m in ("v2","v3","group","native","bundle")):
        source="epoch_bench"
        extra.append("-DEB_"+kind.removeprefix("epoch-bench-").upper()+"=1")
    if kind in ("redo-tail-warm","redo-tail-empty-fail","redo-tail-empty-recover"):
        source="redo_tail_guard"
        extra.append("-DTG_"+kind.removeprefix("redo-tail-").replace("-","_").upper()+"=1")
    if kind in ("redo-replay-warm","redo-replay-warm-home-fail","redo-replay-recover-flush-fail"):
        source="redo_replay_guard"
        extra.append("-DRG_"+kind.removeprefix("redo-replay-").replace("-","_").upper()+"=1")
    if kind in tuple("epoch-queue-bench-"+m+"-"+w for m in ("v3","pair","queue","queuebio","queuemulti","native") for w in ("small","wide4","wide8","multi","serial")):
        source="epoch_queue_bench"
        mode,work=kind.removeprefix("epoch-queue-bench-").split("-")
        extra.extend(["-DQB_"+mode.upper()+"=1","-DQB_"+work.upper()+"=1"])
    if kind in tuple("packed-bench-"+m+"-"+w for m in ("fixed","packed","highwater","fuse","highfuse","native") for w in ("small","wide4","wide8","multi","serial")):
        source="epoch_queue_bench";mode,work=kind.removeprefix("packed-bench-").split("-");extra.extend(["-DQB_"+("QUEUE" if mode=="fixed" else mode.upper())+"=1","-DQB_"+work.upper()+"=1"])
    if kind in tuple("redo-epoch-queue-"+m for m in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")):
        source="redo_epoch_queue"
        mode=kind.removeprefix("redo-epoch-queue-")
        if mode in ("multi-clean","multi-cut","recover-multi-new"):
            extra.extend(["-DQ_MULTI=1","-DQ_"+{"multi-clean":"MULTI_CLEAN","multi-cut":"CUT","recover-multi-new":"RECOVER_NEW"}[mode]+"=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind in ("redo-multibio-max-prep","redo-multibio-max-cut","redo-multibio-max-recover"):
        source="redo_epoch_queue";extra.extend(["-DQ_MAX=1","-DQ_MULTI=1","-DQ_MULTIBIO=1"])
        if kind.endswith("prep"):extra.append("-DQ_MAX_PREP=1")
        elif kind.endswith("recover"):extra.append("-DQ_RECOVER_NEW=1")
        else:extra.append("-DQ_CUT=1")
    if kind in tuple("redo-multibio-queue-"+m for m in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")):
        source="redo_epoch_queue";extra.append("-DQ_MULTIBIO=1")
        mode=kind.removeprefix("redo-multibio-queue-")
        if mode in ("multi-clean","multi-cut","recover-multi-new"):
            extra.extend(["-DQ_MULTI=1","-DQ_"+{"multi-clean":"MULTI_CLEAN","multi-cut":"CUT","recover-multi-new":"RECOVER_NEW"}[mode]+"=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind in tuple("redo-packed-"+m for m in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")):
        source="redo_packed"
        mode=kind.removeprefix("redo-packed-")
        if mode in ("multi-clean","multi-cut","recover-multi-new"):
            extra.extend(["-DQ_MULTI=1","-DQ_"+{"multi-clean":"MULTI_CLEAN","multi-cut":"CUT","recover-multi-new":"RECOVER_NEW"}[mode]+"=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind in TUNED_BENCH_KINDS:
        source="packed_shadow_bench";mode,work=kind.removeprefix("packed-tuned-dsync-").split("-");policy=mode.removeprefix("ref")
        extra.extend(["-DQB_"+policy.upper()+"=1","-DQB_"+work.upper()+"=1","-DQB_DSYNC_ONLY=1"])
        if not mode.startswith("ref") and mode!="native":extra.append("-DQB_CRC_EXPECTED=1")
    if kind in SHADOW_BENCH_KINDS:
        source="packed_shadow_bench"
        prefix="packed-shadow-dsync-" if kind.startswith("packed-shadow-dsync-") else "packed-shadow-bench-"
        mode,work=kind.removeprefix(prefix).split("-");extra.extend(["-DQB_"+mode.upper()+"=1","-DQB_"+work.upper()+"=1"])
        if prefix=="packed-shadow-dsync-":extra.append("-DQB_DSYNC_ONLY=1")
    if kind in tuple("packed-adaptive-bench-"+m+"-"+w for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")):
        source="packed_adaptive_bench"
        mode,work=kind.removeprefix("packed-adaptive-bench-").split("-")
        extra.extend(["-DQB_"+mode.upper()+"=1","-DQB_"+work.upper()+"=1"])
    if kind in tuple("packed-final-dsync-bench-"+m+"-"+w for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")):
        source="packed_adaptive_bench"
        mode,work=kind.removeprefix("packed-final-dsync-bench-").split("-")
        extra.extend(["-DQB_DSYNC_ONLY=1","-DQB_"+mode.upper()+"=1","-DQB_"+work.upper()+"=1"])
    if kind in tuple("redo-packed-adaptive-"+m for m in ("options","clean","aligned","multi-clean","control","adapt-serial")):
        source="redo_packed_partial"
        mode=kind.removeprefix("redo-packed-adaptive-")
        extra.append("-DQ_ADAPT=1")
        if mode=="multi-clean":extra.extend(["-DQ_MULTI=1","-DQ_MULTI_CLEAN=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind in tuple("redo-packed-partial-"+m for m in ("options","clean","aligned","rmw","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","recover-multi-new")):
        source="redo_packed_partial"
        mode=kind.removeprefix("redo-packed-partial-")
        if mode in ("multi-clean","multi-cut","recover-multi-new"):
            extra.extend(["-DQ_MULTI=1","-DQ_"+{"multi-clean":"MULTI_CLEAN","multi-cut":"CUT","recover-multi-new":"RECOVER_NEW"}[mode]+"=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind=="redo-packed-shadow-crc-compat-old":
        source="redo_packed_shadow";extra.extend(["-DQ_RECOVER=1","-DQ_PARTIAL=1","-DQ_STEPS=3"])
    if kind=="redo-packed-shadow-crc-cpu-cut":
        source="redo_packed_shadow";extra.extend(["-DQ_FUSED=1","-DQ_PARTIAL=1","-DQ_CRC_CPU=1"])
    if kind in tuple("redo-packed-shadow-"+m for m in SHADOW_MODES):
        source="redo_packed_shadow";mode=kind.removeprefix("redo-packed-shadow-")
        if mode.startswith("async-"):
            extra.append("-DQ_ASYNC_PROOF=1");mode=mode.removeprefix("async-")
        if "multi" in mode:extra.append("-DQ_MULTI=1")
        if "partial" in mode:extra.append("-DQ_PARTIAL=1")
        if "wide" in mode or mode=="clean-fused":extra.append("-DQ_WIDE=1")
        if "fused" in mode or mode=="wrap":extra.append("-DQ_FUSED=1")
        if mode.endswith("options"):extra.append("-DQ_OPTIONS=1")
        elif mode.startswith("clean"):extra.append("-DQ_CLEAN=1")
        elif mode=="disjoint":extra.append("-DQ_DISJOINT=1")
        elif mode=="wrap":extra.append("-DQ_WRAP=1")
        elif mode.endswith("-fail"):extra.append("-DQ_FAIL=1")
        elif mode.endswith("warm"):extra.append("-DQ_WARM=1")
        elif mode.startswith("recover-"):extra.extend(["-DQ_RECOVER=1","-DQ_STEPS="+("40" if mode.endswith("wrap") else "2" if mode.endswith("two") else "3")])
        elif mode.startswith("reject-"):
            extra.append("-DQ_REFUSE=1")
            if mode=="reject-v2":extra.append("-DQ_OLD_CONTROL=1")
    if kind in ("redo-packed-shadow-max-options","redo-packed-shadow-max-cut","redo-packed-shadow-max-recover"):
        source="redo_packed_joint_max";extra.extend(["-DQ_MULTI=1","-DQ_SHADOW_V2=1"])
        if kind.endswith("options"):extra.append("-DQ_FUSE_OPTIONS=1")
        elif kind.endswith("recover"):extra.append("-DQ_FUSE_RECOVER_NEW=1")
    if kind in ("redo-packed-pool-joint-max-options","redo-packed-pool-joint-max-cut","redo-packed-pool-joint-max-recover"):
        source="redo_packed_joint_max"
        extra.extend(["-DQ_MULTI=1","-DQ_POOL_BATCH=1"])
        if kind.endswith("options"):extra.append("-DQ_FUSE_OPTIONS=1")
        elif kind.endswith("recover"):extra.append("-DQ_FUSE_RECOVER_NEW=1")
    if kind in ("redo-packed-joint-max-options","redo-packed-joint-max-cut","redo-packed-joint-max-recover"):
        source="redo_packed_joint_max"
        extra.append("-DQ_MULTI=1")
        if kind.endswith("options"):extra.append("-DQ_FUSE_OPTIONS=1")
        elif kind.endswith("recover"):extra.append("-DQ_FUSE_RECOVER_NEW=1")
    if kind in tuple("redo-packed-joint-"+m for m in ('options','clean','cut','multi-cut','home-fail','payload-fail','firstflush-fail','tail-fail','cert-fail','secondflush-fail','warm','recover-prior','recover-new','recover-multi-new')):
        source="redo_packed_joint"
        mode=kind.removeprefix("redo-packed-joint-")
        if mode in ("multi-cut","recover-multi-new"):extra.append("-DQ_MULTI=1")
        if mode=="clean":extra.extend(["-DQ_FUSE_CLEAN=1","-DQ_ADAPT=1"])
        elif mode=="options":extra.append("-DQ_FUSE_OPTIONS=1")
        elif mode=="warm":extra.append("-DQ_FUSE_WARM=1")
        elif mode.endswith("-fail"):extra.append("-DQ_FUSE_FAIL=1")
        elif mode=="recover-prior":extra.append("-DQ_FUSE_RECOVER_PRIOR=1")
        elif mode in ("recover-new","recover-multi-new"):extra.append("-DQ_FUSE_RECOVER_NEW=1")
    if kind in tuple("redo-packed-pool-"+m for m in ('options', 'normal', 'wrap-prep', 'wrap-cut', 'wrap-fail', 'wrap-postflush', 'wide-cut', 'max-cut', 'max-fail', 'recover-wrap-prior', 'recover-wrap-new', 'recover-wide-new', 'recover-max-old', 'recover-max-new')):
        source="redo_packed_pool";mode=kind.removeprefix("redo-packed-pool-");extra.append("-DQ_HIGHWATER=1")
        if "wrap" in mode or mode=="normal":extra.append("-DQ_POOL_SERIAL=1")
        if "max" in mode:extra.extend(["-DQ_MAX=1","-DQ_MULTI=1"])
        if "wide" in mode:extra.append("-DQ_LARGE=1")
        if mode.startswith("recover-wrap-"):extra.append("-DQ_POOL_RECOVER_WRAP_"+mode.rsplit("-",1)[-1].upper()+"=1")
        elif mode.startswith("recover-"):extra.append("-DQ_POOL_RECOVER_"+mode.rsplit("-",1)[-1].upper()+"=1")
        else:extra.append("-DQ_POOL_"+mode.replace("-","_").upper()+"=1")
    if kind in tuple("redo-packed-fuse-"+m for m in ('options', 'clean', 'cut', 'multi-cut', 'single-cut', 'home-fail', 'payload-fail', 'firstflush-fail', 'tail-fail', 'cert-fail', 'secondflush-fail', 'warm', 'recover-prior', 'recover-new', 'recover-multi-prior', 'recover-multi-new', 'recover-single-prior', 'recover-single-new')):
        source="redo_packed_fusion";mode=kind.removeprefix("redo-packed-fuse-")
        if "multi" in mode:extra.append("-DQ_MULTI=1")
        if "single" in mode:extra.append("-DQ_FUSE_SINGLE=1")
        if mode.startswith("recover-"):extra.append("-DQ_FUSE_RECOVER_"+mode.rsplit("-",1)[-1].upper()+"=1")
        elif mode.endswith("-fail"):extra.append("-DQ_FUSE_FAIL=1")
        elif mode in ("options","clean","warm"):extra.append("-DQ_FUSE_"+mode.upper()+"=1")
    if kind in tuple("redo-packed-high-"+m for m in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")):
        source="redo_packed";extra.append("-DQ_HIGHWATER=1")
        mode=kind.removeprefix("redo-packed-high-")
        if mode in ("multi-clean","multi-cut","recover-multi-new"):
            extra.extend(["-DQ_MULTI=1","-DQ_"+{"multi-clean":"MULTI_CLEAN","multi-cut":"CUT","recover-multi-new":"RECOVER_NEW"}[mode]+"=1"])
        else:extra.append("-DQ_"+mode.replace("-","_").upper()+"=1")
    if kind in tuple("redo-multiowner-"+m for m in ("prep","options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","control","stress")):
        source="redo_epoch_multi"
        extra.append("-DMOWN_"+kind.removeprefix("redo-multiowner-").replace("-","_").upper()+"=1")
    if kind in tuple("redo-multiowner-bundle-"+m for m in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","control","stress")):
        source="redo_epoch_multi"
        extra.extend(["-DMOWN_BUNDLE=1","-DMOWN_"+kind.removeprefix("redo-multiowner-bundle-").replace("-","_").upper()+"=1"])
    if kind in tuple("redo-epoch-"+m for m in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","overlap-control")):
        source="redo_epoch"
        extra.append("-DEPOCH_"+kind.removeprefix("redo-epoch-").replace("-","_").upper()+"=1")
    if kind in tuple("redo-epoch-bundle-"+m for m in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","overlap-control","large")):
        source="redo_epoch"
        extra.extend(["-DEPOCH_BUNDLE=1","-DEPOCH_"+kind.removeprefix("redo-epoch-bundle-").replace("-","_").upper()+"=1"])
    if kind in ("redo-bench-prep","redo-bench-sync","redo-bench-async","redo-bench-native","redo-bench-coalesce","redo-bench-fence","redo-bench-both","redo-bench-batch","redo-bench-overlap","redo-bench-mixbase","redo-bench-mixoverlap","redo-bench-mixnative","redo-bench-merge","redo-bench-mixmerge","redo-bench-borrow","redo-bench-mixborrow","redo-bench-fua","redo-bench-mixfua"):
        source="redo_bench"
        mode=kind.removeprefix("redo-bench-")
        if mode in ("mixbase","mixoverlap","mixnative","mixmerge","mixborrow","mixfua"):
            extra.extend(["-DRB_MIXED=1","-DRB_"+{"mixbase":"BATCH","mixoverlap":"OVERLAP","mixnative":"NATIVE","mixmerge":"MERGE","mixborrow":"BORROW","mixfua":"FUA"}[mode]+"=1"])
        else:extra.append("-DRB_"+mode.upper()+"=1")
    if kind in ("redo-log-bio-clean","redo-log-bio-max-cut","redo-log-bio-payload-fail","redo-log-bio-marker-fail","redo-log-bio-postflush-fail","redo-log-bio-warm-retry"):
        source="redo_m3"
        mode={"redo-log-bio-clean":"M3_CLEAN","redo-log-bio-max-cut":"M5_MAX_CUT","redo-log-bio-payload-fail":"M5_PAYLOAD_FAIL","redo-log-bio-marker-fail":"M10_MARKER_FAIL","redo-log-bio-postflush-fail":"M10_MARKER_FAIL","redo-log-bio-warm-retry":"M5_PAYLOAD_FAIL"}[kind]
        extra.extend(["-D"+mode+"=1","-DM11_LOG_BIO=1","-DM5_BATCH=1","-DM4_FENCE=1","-DM4_COALESCE=1"])
        if kind in ("redo-log-bio-payload-fail","redo-log-bio-marker-fail","redo-log-bio-postflush-fail","redo-log-bio-warm-retry"):extra.append("-DM10_TRACE_FAULT=1")
        if kind=="redo-log-bio-warm-retry":extra.append("-DM11_WARM_RETRY=1")
    if kind=="redo-log-bio-multi-cut":
        source="redo_epoch_multi";extra.extend(["-DMOWN_LOG_BIO=1","-DMOWN_CUT=1"])
    if kind=="redo-log-bio-warm-epoch":
        source="redo_replay_guard";extra.extend(["-DRG_LOG_BIO=1","-DRG_WARM=1"])
    if kind in ("redo-m10-clean","redo-m10-max-cut","redo-m10-payload-fail","redo-m10-marker-fail","redo-m10-preflush-fail","redo-m10-postflush-fail"):
        source="redo_m3"
        mode={"redo-m10-clean":"M3_CLEAN","redo-m10-max-cut":"M5_MAX_CUT","redo-m10-payload-fail":"M5_PAYLOAD_FAIL","redo-m10-marker-fail":"M10_MARKER_FAIL","redo-m10-preflush-fail":"M10_MARKER_FAIL","redo-m10-postflush-fail":"M10_MARKER_FAIL"}[kind]
        extra.extend(["-D"+mode+"=1","-DM10_FUA=1","-DM9_BORROW=1","-DM5_BATCH=1","-DM4_FENCE=1","-DM4_COALESCE=1"])
        if kind in ("redo-m10-preflush-fail","redo-m10-postflush-fail"):extra.append("-DM10_TRACE_FAULT=1")
    if kind in ("redo-m9-clean","redo-m9-max-cut","redo-m9-payload-fail"):
        source="redo_m3"
        mode={"redo-m9-clean":"M3_CLEAN","redo-m9-max-cut":"M5_MAX_CUT","redo-m9-payload-fail":"M5_PAYLOAD_FAIL"}[kind]
        extra.extend(["-D"+mode+"=1","-DM9_BORROW=1","-DM5_BATCH=1","-DM4_FENCE=1","-DM4_COALESCE=1"])
    if kind in ("redo-m8-clean","redo-m8-cut","redo-m8-worker-fail"):
        source="redo_overlap"
        extra.extend(["-DM8_MERGE=1","-DM8_"+kind.removeprefix("redo-m8-").replace("-","_").upper()+"=1"])
    if kind in ("redo-m7-clean","redo-m7-coalesce","redo-m7-cut","redo-m7-worker-fail","redo-m7-recover","redo-m7-pressure","redo-m7-pressure-fail"):
        source="redo_overlap"
        mode=kind.removeprefix("redo-m7-").replace("-","_").upper()
        extra.append("-DM7_"+mode+"=1")
    if kind in ("redo-m5-max-cut","redo-m5-payload-fail","redo-m5-recover-max"):
        source="redo_m3"
        extra.append("-DM5_"+kind.removeprefix("redo-m5-").replace("-","_").upper()+"=1")
        if kind!="redo-m5-recover-max":
            extra.extend(["-DM5_BATCH=1","-DM4_FENCE=1","-DM4_COALESCE=1"])
    if kind in ("redo-m4-fence-cut","redo-m4-worker-fail","redo-m4-clean"):
        source="redo_m3"
        extra.append("-DM4_FENCE=1")
        if kind=="redo-m4-fence-cut":
            extra.append("-DM3_SUCCESS_CUT=1")
        elif kind=="redo-m4-worker-fail":
            extra.extend(["-DM3_WORKER_FAIL=1","-DM4_COALESCE=1"])
        else:
            extra.extend(["-DM3_CLEAN=1","-DM4_COALESCE=1"])
    if kind in ("redo-m3-clean","redo-m3-success-cut","redo-m3-worker-fail","redo-m3-recover-success","redo-m3-recover-worker"):
        source="redo_m3"
        extra.append("-DM3_"+kind.removeprefix("redo-m3-").replace("-","_").upper()+"=1")
    if kind in ("redo-m2-init","redo-m2-fail","redo-m2-recover-old","redo-m2-recover-new"):
        source="redo_m2"
        extra.append("-DREDO_"+kind.removeprefix("redo-m2-").replace("-","_").upper()+"=1")
    if kind.startswith("journal-"):
        mode=kind.removeprefix("journal-").replace("-","_").upper()
        extra.append("-DJOURNAL_"+mode+"=1")
    if kind.startswith("resident-"):
        mode=kind.removeprefix("resident-").replace("-","_").upper()
        extra.append("-DRESIDENT_"+mode+"=1")
    if kind.startswith("create-"):
        mode=kind.removeprefix("create-").replace("-","_").upper()
        extra.append("-DCREATE_"+mode+"=1")
    if kind.startswith("resize-"):
        mode=kind.removeprefix("resize-").replace("-","_").upper()
        extra.append("-DRESIZE_"+mode+"=1")
    if kind.startswith("nameedit-"):
        source="nameedit"
        extra.append("-DEDIT_"+kind.removeprefix("nameedit-").replace("-","_").upper()+"=1")
    if kind.startswith("timesw-"):
        source="timesw"
        extra.append("-DTIMESW_"+kind.removeprefix("timesw-").replace("-","_").upper()+"=1")
    if kind=="redo-m10-group-cut":
        source="group_commit"
        extra.extend(["-DGC_REDO=1","-DGC_GROUPED=1","-DGC_REDO_OVERLAP=1","-DGC_REDO_MERGE=1","-DGC_REDO_BORROW=1","-DGC_REDO_FUA=1","-DGC_SUCCESS_CUT=1"])
    elif kind=="redo-m9-group-cut":
        source="group_commit"
        extra.extend(["-DGC_REDO=1","-DGC_GROUPED=1","-DGC_REDO_OVERLAP=1","-DGC_REDO_MERGE=1","-DGC_REDO_BORROW=1","-DGC_SUCCESS_CUT=1"])
    elif kind in ("redo-group-options","redo-group-cut","redo-group-fail","redo-group-recover-new","redo-group-recover-old","redo-group-nonadj","redo-group-different","redo-group-solo"):
        source="group_commit"
        mode={"redo-group-options":"REDO_OPTIONS","redo-group-cut":"SUCCESS_CUT","redo-group-fail":"FAIL","redo-group-recover-new":"RECOVER_NEW","redo-group-recover-old":"RECOVER_OLD","redo-group-nonadj":"NONADJ","redo-group-different":"DIFFERENT","redo-group-solo":"SOLO"}[kind]
        extra.extend(["-DGC_REDO=1","-DGC_"+mode+"=1"])
        if not kind.startswith("redo-group-recover-"):
            extra.append("-DGC_ADAPTIVE=1" if kind=="redo-group-solo" else "-DGC_GROUPED=1")
    elif kind in tuple(f"redo-group-bench-{v}" for v in ("ungrouped","static","adaptive","native","overlapstatic","overlapadaptive","mergestatic","mergeadaptive","borrowstatic","borrowadaptive","fuastatic","fuaadaptive")):
        source="group_commit"
        extra.extend(["-DGC_REDO=1","-DGC_REDO_SUSTAIN=1"])
        mode=kind.removeprefix("redo-group-bench-")
        if mode.startswith("fua"):
            extra.extend(["-DGC_REDO_OVERLAP=1","-DGC_REDO_MERGE=1","-DGC_REDO_FUA=1"]);mode=mode.removeprefix("fua")
        elif mode.startswith("borrow"):
            extra.extend(["-DGC_REDO_OVERLAP=1","-DGC_REDO_MERGE=1","-DGC_REDO_BORROW=1"]);mode=mode.removeprefix("borrow")
        elif mode.startswith("merge"):
            extra.extend(["-DGC_REDO_OVERLAP=1","-DGC_REDO_MERGE=1"]);mode=mode.removeprefix("merge")
        elif mode.startswith("overlap"):
            extra.append("-DGC_REDO_OVERLAP=1");mode=mode.removeprefix("overlap")
        if mode!="ungrouped":extra.append("-DGC_"+{"static":"GROUPED","adaptive":"ADAPTIVE","native":"NATIVE"}[mode]+"=1")
    elif kind.startswith("group-commit-bench-"):
        source="group_commit"
        variant,workload,layout=kind.removeprefix("group-commit-bench-").split("-")
        if variant not in ("prior","grouped","native","staticprior","staticnew","adaptive") or workload not in ("pair","solo","nonadj","different","sync") or layout not in ("1","4","16","32"):
            raise RuntimeError("Only explicit synthetic group-commit cases")
        if variant in ("grouped","staticprior","staticnew"):extra.append("-DGC_GROUPED=1")
        if variant=="adaptive":extra.append("-DGC_ADAPTIVE=1")
        if variant=="native":extra.append("-DGC_NATIVE=1")
        if workload!="pair":extra.append("-DGC_"+workload.upper()+"=1")
    elif kind in ("adaptive-group-fail","adaptive-group-success-cut","adaptive-group-stress","adaptive-group-options","adaptive-group-burst"):
        source="group_commit"
        mode={"adaptive-group-fail":"FAIL","adaptive-group-success-cut":"SUCCESS_CUT","adaptive-group-stress":"STRESS",
              "adaptive-group-options":"ADAPTIVE_OPTIONS","adaptive-group-burst":"BURST"}[kind]
        extra.extend(["-DGC_ADAPTIVE=1","-DGC_"+mode+"=1"])
    elif kind in ("group-commit-fail","group-commit-options","group-commit-success-cut","group-commit-stress","group-commit-partial","group-commit-recover-old","group-commit-recover-new","group-commit-prime"):
        source="group_commit"
        extra.append("-DGC_"+kind.removeprefix("group-commit-").replace("-","_").upper()+"=1")
        if kind not in ("group-commit-recover-old","group-commit-recover-new","group-commit-prime"):
            extra.append("-DGC_GROUPED=1")
    if kind=="fragment-write-prep":
        source="alloc-prep"
        extra.append("-DRNTFS_FRAGMENT_WRITE_PREP=1")
    elif kind.startswith("fragment-write-bench-"):
        source="fragment_write"
        variant,layout=kind.removeprefix("fragment-write-bench-").rsplit("-",1)
        if variant not in ("prior","serial","grouped","native","readprior","readgroup") or layout not in ("1","4","16","32"):
            raise RuntimeError("Only explicit synthetic ordinary fragmented write benchmark")
        extra.append("-DFRAG_BENCH=1")
        if variant in ("grouped","readprior","readgroup"):extra.append("-DFRAG_GROUP=1")
        if variant=="readgroup":extra.append("-DFRAG_READ_GROUP=1")
        if variant=="native":extra.append("-DFRAG_NATIVE=1")
    elif kind in ("fragment-write-old-read-fail","fragment-write-read-write-fail","fragment-write-read-partial","fragment-write-read-options"):
        source="fragment_write"
        mode={"fragment-write-old-read-fail":"OLD_READ_FAIL","fragment-write-read-write-fail":"FAIL",
              "fragment-write-read-partial":"PARTIAL","fragment-write-read-options":"READ_OPTIONS"}[kind]
        extra.extend(["-DFRAG_"+mode+"=1","-DFRAG_READ_GROUP=1","-DFRAG_GROUP=1"])
    elif kind in ("fragment-write-init","fragment-write-fail","fragment-write-recover","fragment-write-recovery-fail","fragment-write-refuse","fragment-write-options","fragment-write-partial"):
        source="fragment_write"
        mode=kind.removeprefix("fragment-write-").replace("-","_").upper()
        extra.append("-DFRAG_"+mode+"=1")
        if kind in ("fragment-write-fail","fragment-write-partial"):extra.append("-DFRAG_GROUP=1")
    if kind=="alloc-prep-cross":
        source="alloc-prep"
        extra.append("-DRNTFS_CROSS_LINK_PREP=1")
    if kind.startswith("linkwc-"):
        source="linkw"
        extra.extend(["-DLINKW_CROSS=1","-DLINKW_"+kind.removeprefix("linkwc-").replace("-","_").upper()+"=1"])
    if kind.startswith("linkw-"):
        source="linkw"
        extra.append("-DLINKW_"+kind.removeprefix("linkw-").replace("-","_").upper()+"=1")
    if kind=="readspan-compare":
        source="large-runs-bench"
        extra.append("-DRNTFS_READSPAN_COMPARE=1")
    if kind in ("readspan-fault","readspan-once"):
        source="readspan-fault"
        if kind=="readspan-once":extra.append("-DRNTFS_MULTI_ONCE=1")
    if kind.startswith("audit-"):
        source="audit"
        extra.append("-DAUDIT_"+kind.removeprefix("audit-").replace("-","_").upper()+"=1")
    if kind.startswith("moveedit-"):
        source="moveedit"
        extra.append("-DMOVE_"+kind.removeprefix("moveedit-").replace("-","_").upper()+"=1")
    if kind.startswith("diredit-"):
        source="diredit"
        extra.append("-DDIR_"+kind.removeprefix("diredit-").replace("-","_").upper()+"=1")
    if kind.startswith("index-deep-") and kind != "index-deep-prep":
        source="index-deep"
        extra.append("-DIC_"+kind.removeprefix("index-deep-").replace("-","_").upper()+"=1")
    if kind.startswith("index-split-") and kind != "index-split-prep":
        source="index-split"
        extra.append("-DIS_"+kind.removeprefix("index-split-").replace("-","_").upper()+"=1")
    if kind.startswith("index-deepgrow-") and kind != "index-deepgrow-mass-prep":
        source="index-deepgrow"
        extra.append("-DIG_"+kind.removeprefix("index-deepgrow-").replace("-","_").upper()+"=1")
    if kind.startswith("index-separator-"):
        source="index-separator"
        extra.append("-DISP_"+kind.removeprefix("index-separator-").replace("-","_").upper()+"=1")
    if kind.startswith("index-crossleaf-"):
        source="index-crossleaf"
        extra.append("-DIX_"+kind.removeprefix("index-crossleaf-").replace("-","_").upper()+"=1")
    if kind.startswith("index-dir-"):
        source="index-dir"
        extra.append("-DID_"+kind.removeprefix("index-dir-").replace("-","_").upper()+"=1")
    if kind.startswith("index-promote-") and kind != "index-promote-prep":
        source="index-promote"
        extra.append("-DIP_"+kind.removeprefix("index-promote-").replace("-","_").upper()+"=1")
    if kind.startswith("index-name-"):
        source="index-name"
        extra.append("-DIN_"+kind.removeprefix("index-name-").replace("-","_").upper()+"=1")
    if kind.startswith("index-resize-"):
        source="index-resize"
        extra.append("-DIR_"+kind.removeprefix("index-resize-").replace("-","_").upper()+"=1")
    if kind.startswith("index-create-") and kind != "index-create-prep":
        source="index-create"
        extra.append("-DIC_"+kind.removeprefix("index-create-").replace("-","_").upper()+"=1")
    if kind=="prepare-dirperf":source="prepare_dirperf"
    if kind.startswith("allocate-"):
        source="allocate"
        mode=kind.removeprefix("allocate-").replace("-","_").upper()
        extra.append("-DALLOCATE_"+mode+"=1")
    if kind.startswith("grow-"):
        source="grow"
        mode=kind.removeprefix("grow-").replace("-","_").upper()
        extra.append("-DGROW_"+mode+"=1")
    if kind.startswith("free-"):
        source="free_one"
        mode=kind.removeprefix("free-").replace("-","_").upper()
        extra.append("-DFREE_"+mode+"=1")
    if kind.startswith("two-"):
        source="two"
        mode=kind.removeprefix("two-").replace("-","_").upper()
        extra.append("-DTWO_"+mode+"=1")
    if kind.startswith("mapped-"):
        source="mapped"
        mode=kind.removeprefix("mapped-").replace("-","_").upper()
        extra.append("-DMAPPED_"+mode+"=1")
    if kind.startswith("many-"):
        source="many"
        mode=kind.removeprefix("many-").replace("-","_").upper()
        extra.append("-DMANY_"+mode+"=1")
    if kind.startswith("promote-"):
        source="promote"
        mode,old,new,frag=kind.removeprefix("promote-").rsplit("-",3)
        modes=("pwrite","truncate","append","newfile","fail","recovery-fail","recover-old","recover-new","refuse","recovery-refuse")
        if old not in ("0",)+tuple(str(i) for i in range(5,12)) or new not in tuple(str(i) for i in range(2,13)) or int(new)<=int(old) or frag not in ("0","1") or (frag=="1" and old=="0") or mode not in modes:
            raise RuntimeError("Unsupported resident/large extension guest")
        extra.extend(["-DPROMOTE_"+mode.replace("-","_").upper()+"=1","-DPROMOTE_OLD="+old,"-DPROMOTE_NEW="+new])
        if frag=="1":extra.append("-DPROMOTE_FRAGMENT=1")
    if kind.startswith("large-life-"):
        source="large"
        mode,prefix,n,keep=kind.removeprefix("large-life-").rsplit("-",3)
        modes=("same","append","tail","zero","zero-trunc","realloc","fail-same","fail-tail","fail-zero","recovery-fail","recover-old","recover-same","recover-tail","recover-zero","refuse-same","refuse-tail","refuse-zero","refuse-wide-tail","refuse-wide-zero","recovery-refuse")
        if prefix not in tuple(str(i) for i in range(1,5)) or n not in tuple(str(i) for i in range(5,13)) or keep not in tuple(str(i) for i in range(1,13)) or int(keep)>int(n) or mode not in modes:
            raise RuntimeError("Unsupported large lifecycle guest")
        extra.extend(["-DLARGE_"+mode.replace("-","_").upper()+"=1","-DLARGE_PREFIX="+prefix,"-DLARGE_N="+n,"-DLARGE_KEEP="+keep])
    if kind.startswith("small-write-bench-"):
        source="small_write_bench"
        variant,case=kind.removeprefix("small-write-bench-").rsplit("-",1)
        if variant not in ("prior","serial","batch","native") or case not in tuple(str(i) for i in range(1,7)):
            raise RuntimeError("Only explicit synthetic ordinary write benchmark")
        extra.append("-DSMALL_CASE="+case)
        if variant=="batch":extra.append("-DSMALL_BENCH_BATCH=1")
        if variant=="native":extra.append("-DSMALL_BENCH_NATIVE=1")
    if kind in ("bulk-bench-baseline","bulk-bench-batch","bulk-bench-native","bulk-bench-steps","bulk-bench-baseline-write","bulk-bench-batch-write","bulk-bench-native-write","bulk-bench-prior-write"):
        source="bulk_bench"
        mode=kind.removeprefix("bulk-bench-")
        if mode.endswith("-write"):
            extra.append("-DBULK_BENCH_WRITE=1");mode=mode.removesuffix("-write")
        if mode=="prior":mode="batch"
        extra.append("-DBULK_BENCH_"+mode.upper()+"=1")
    elif kind.startswith("bulk-"):
        source="bulk"
        mode,old,new=kind.removeprefix("bulk-").rsplit("-",2)
        if old not in tuple(str(i) for i in range(1,5)) or new not in tuple(str(i) for i in range(5,13)) or mode not in ("pwrite","truncate","append","overwrite","fail","recovery-fail","recover-old","recover-new","refuse","recovery-refuse"):
            raise RuntimeError("Unsupported bulk growth guest")
        extra.extend(["-DBULK_"+mode.replace("-","_").upper()+"=1","-DBULK_OLD="+old,"-DBULK_NEW="+new])
    if kind in ("index-nr-prep","index-nr-large-prep"):
        source="index_nr_prep"
        if kind=="index-nr-large-prep":extra.append("-DINR_LARGE_PREP=1")
    if kind.startswith("index-nr-bench-"):
        source="index_nr_bench"
        variant,count=kind.removeprefix("index-nr-bench-").rsplit("-",1)
        if variant not in ("rust","native") or count not in ("3","8","11"):
            raise RuntimeError("Only explicit synthetic indexed unlink benchmark")
        extra.append("-DINR_N="+count)
        if variant=="native":extra.append("-DINR_BENCH_NATIVE=1")
    elif kind.startswith("index-nr-") and kind not in ("index-nr-prep","index-nr-large-prep"):
        source="index_nr_guest"
        mode,count=kind.removeprefix("index-nr-").rsplit("-",1)
        if count not in tuple(str(i) for i in range(1,13)) or mode not in ("init","success","fail","recovery-fail","recover-old","recover-new","refuse","refuse-separator","refuse-wide","refuse-cap","recovery-refuse") or (count=="12")!=(mode=="refuse-cap"):
            raise RuntimeError("Unsupported indexed nonresident unlink guest")
        extra.extend(["-DINR_"+mode.replace("-","_").upper()+"=1","-DINR_N="+count])
    if kind.startswith("unlink-large-"):
        source="unlink_large"
        mode,count,pattern=kind.removeprefix("unlink-large-").rsplit("-",2)
        modes=("success","reuse","fail","recovery-fail","recover-old","recover-new","refuse","refuse-wide","refuse-cap","recovery-refuse","native-prep")
        if count not in tuple(str(i) for i in range(4,13)) or pattern not in ("0","1","2") or mode not in modes or (count=="12")!=(mode=="refuse-cap") or (mode=="native-prep" and pattern!="2"):
            raise RuntimeError("Unsupported bounded large closed unlink guest")
        extra.extend(["-DUN_"+mode.replace("-","_").upper()+"=1","-DUN_N="+count,"-DUN_PATTERN="+pattern])
    if kind.startswith("unlink-many-"):
        source="unlink_many"
        mode,count=kind.removeprefix("unlink-many-").rsplit("-",1)
        if count not in ("1","2","3") or mode not in ("success","reuse","fail","recovery-fail","recover-old","recover-new","refuse","refuse-wide","recovery-refuse"):
            raise RuntimeError("Unsupported nonresident unlink guest")
        extra.extend(["-DUN_"+mode.replace("-","_").upper()+"=1","-DUN_N="+count])
    if kind.startswith("release-"):
        source="release"
        mode,count=kind.removeprefix("release-").rsplit("-",1)
        if count not in ("2","3","4"):raise RuntimeError("Unsupported release fixture count")
        extra.extend(["-DREL_"+mode.replace("-","_").upper()+"=1","-DREL_N="+count])
    if kind in ("readstress","readfault","readfault-once","mftfault"):
        source="readstress"
        if kind in ("readfault","readfault-once"):extra=["-DRNTFS_READ_FAULT=1"]
        if kind=="readfault-once":extra.append("-DRNTFS_FAULT_ONCE=1")
        if kind=="mftfault":extra=["-DRNTFS_MFT_FAULT=1"]
        if kind=="readstress":extra=["-DRNTFS_EXPECT_LARGE=1"]
    if kind=="metabench" and os.environ.get("RNTFS_META_NAMEEDIT")=="1":
        extra.append("-DMETABENCH_NAMEEDIT=1")
    if source in ("bulk","promote","large","allocate","grow","free_one","two","mapped","many","release") and os.environ.get("RNTFS_BATCH_ALLOC_TEST")=="1":
        extra.append("-DRNTFS_BATCH_ALLOC_TEST=1")
    run("cc","-Wall","-Wextra","-O2","-static","-pthread",*extra,ROOT/"guest"/(source+".c"),"-o",root/"init")
    if kind not in ("prepare","attrlist-prepare","prepare-dirperf"):
        shutil.copyfile(ROOT/"rust_ntfs.ko",root/"rust_ntfs.ko")
    if old_module is not None:
        old_module=regular(old_module)
        if old_module.resolve().parent!=TMP.resolve():
            raise RuntimeError("Prior module must be a private regular file in this checkout")
        if kind=="redo-packed-shadow-crc-cpu-cut" and old_module.name=="packed-crc-accelerated-delay.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in TUNED_REFERENCE_KINDS and old_module.name=="packed-v2-rust-crc-control.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind=="redo-packed-shadow-crc-compat-old" and old_module.name=="packed-v2-rust-crc-control.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind=="redo-packed-shadow-reject-v2" and old_module.name=="packed-v1-control.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind=="redo-packed-pool-recover-wrap-new" and old_module.name=="packed-pool-hardened-control.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind=="readspan-compare" and old_module.name=="readspan-old.ko":
            shutil.copyfile(old_module,root/"rust_ntfs_old.ko")
        elif kind in ("bulk-bench-baseline","bulk-bench-steps","bulk-bench-baseline-write","bulk-bench-prior-write") and old_module.name=="bulk-bench-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in tuple(f"small-write-bench-prior-{i}" for i in range(1,7)) and old_module.name=="small-batch-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in tuple(f"fragment-write-bench-prior-{i}" for i in (1,4,16,32)) and old_module.name=="fragment-write-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in tuple(f"fragment-write-bench-readprior-{i}" for i in (1,4,16,32)) and old_module.name=="data-read-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif (kind in ("group-commit-recover-old","group-commit-recover-new","group-commit-prime") or kind in tuple(f"group-commit-bench-prior-{w}-{i}" for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32))) and old_module.name=="group-commit-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in tuple(f"group-commit-bench-staticprior-{w}-{i}" for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32)) and old_module.name=="static-group-baseline.ko":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        elif kind in tuple("packed-bench-fixed-"+w for w in ("small","wide4","wide8","multi","serial")) and old_module.name=="packed-fixed-baseline.ko" and sha(old_module)=="2b3b1a699beb8ad50969fbe6a114367997a9207888d7f14f86595d46a70a8b3c":
            shutil.copyfile(old_module,root/"rust_ntfs.ko")
        else:raise RuntimeError("Prior module only for explicit synthetic comparison")
    elif kind in tuple("packed-bench-fixed-"+w for w in ("small","wide4","wide8","multi","serial")):
        raise RuntimeError("Exact fixed redo build required")
    elif kind in ("readspan-compare","bulk-bench-baseline","bulk-bench-steps","bulk-bench-baseline-write","bulk-bench-prior-write") or kind in tuple(f"small-write-bench-prior-{i}" for i in range(1,7)) or kind in tuple(f"fragment-write-bench-{v}-{i}" for v in ("prior","readprior") for i in (1,4,16,32)) or kind in tuple(f"group-commit-bench-prior-{w}-{i}" for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32)) or kind in ("group-commit-recover-old","group-commit-recover-new","group-commit-prime") or kind in tuple(f"group-commit-bench-staticprior-{w}-{i}" for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32)):
        raise RuntimeError("Exact prior build required")

    if kind in ("init","bench","rw"):
        for cmd in ("ls","cat","sha256sum"):
            src=pathlib.Path(shutil.which(cmd))
            dest=root/"usr/bin"/cmd
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,dest)
            dest.chmod(0o755)
            ldd=run("ldd",src,capture_output=True,text=True).stdout
            for line in ldd.splitlines():
                # Copy exact loader path and all resolved shared dependencies.
                for path in re.findall(r"(?<!\S)/(?:[^\s()]+)",line):
                    lib=pathlib.Path(path)
                    out=root/path.lstrip("/")
                    out.parent.mkdir(parents=True,exist_ok=True)
                    if lib.is_file():
                        shutil.copyfile(lib,out)
                        out.chmod(0o755)
    if kind in ("alloc-prep-cross","linkwc-smoke","linkwc-add-init","linkwc-add-fail","linkwc-remove-fail","linkwc-one","linkwc-two","readspan-compare","prepare","bench","rw","journalbench","journalfrag","journal-init","journal-recover","resident-init","resident-fail","resident-recover-old","resident-recover-new","ns-prep","alloc-prep","allocate-init","allocate-success","allocate-recover-old","allocate-recover-new","metaprep","metabench","create-init","create-fail","create-recover-old","create-recover-new","resize-init","resize-fail","resize-recover-old","resize-recover-new","nameedit-init","nameedit-rename-fail","nameedit-unlink-fail","nameedit-recover-old","nameedit-rename-new","nameedit-unlink-new","moveedit-init","moveedit-fail","moveedit-recover-old","moveedit-recover-new","diredit-init","diredit-mkdir-fail","diredit-rmdir-fail","diredit-recover-old","diredit-mkdir-new","diredit-rmdir-new","compression","attrlist","attrlist-prepare","i30bitmap","mftlist","sector","dirlist","link-prepare","link","prepare-dirperf","dirperf","large-runs-prepare","large-runs","large-runs-bench","streams","grow-success","grow-recover-old","grow-recover-new","grow-recover-shrunk","free-single","free-reallocate","free-success","free-witness","free-recover-old","free-recover-empty","blocks-review","streams-listed","statfs","statfs-rw","statfs-geometry","timestamps", "hardlinks-prepare","hardlinks-link","hardlinks","index-create-prep","index-create-success","index-create-old","index-create-new","index-resize-init","index-resize-old","index-resize-new","index-name-init","index-name-old","index-name-rename-new","index-name-unlink-new","index-deep-prep","index-deep-success","index-deep-old","index-deep-new","dos-lookup","index-promote-prep","index-promote-success","index-promote-old","index-promote-new","index-split-prep","index-split-success","index-split-old","index-split-new","timesw-init","timesw-recover-new","timesw-recover-old","timesw-fail","timesw-smoke","index-dir-mkdir-only","index-dir-success","index-dir-empty","index-dir-present","index-dir-renamed","index-dir-grow","index-crossleaf-success","index-crossleaf-old","index-crossleaf-new","linkw-smoke","linkw-two","linkw-one","linkw-remove-fail","linkw-add-fail","linkw-add-init","metadata","metadata-prepare","index-geometry","mft-count-prepare","mft-count","two-success","two-adjacent","two-back","two-recover-old","two-recover-new","two-back-recover-old","two-back-recover-new","two-adj-recover-old","two-adj-recover-new","mapped-prep3","mapped-prep4","mapped-two","mapped-three","mapped-four","mapped-recover-old","mapped-recover-new","mapped-recover-shrunk","mapped-three-recover-old","mapped-three-recover-new","mapped-four-recover-old","mapped-four-recover-new","many-adjacent","many-forward","many-back","many-recover-old","many-recover-new","many-back-recover-old","many-back-recover-new","release-zero-2","release-zero-3","release-zero-4","release-zero-trunc-2","release-zero-trunc-3","release-zero-trunc-4","release-reallocate-2","release-reallocate-3","release-reallocate-4","release-tail-2","release-tail-3","release-tail-4","release-recover-old-2","release-recover-old-3","release-recover-old-4","release-recover-zero-2","release-recover-zero-3","release-recover-zero-4","release-recover-tail-2","release-recover-tail-3","release-recover-tail-4","index-separator-success","index-separator-old","index-separator-grown","index-separator-renamed","index-deepgrow-root-success","index-deepgrow-deep-success","index-deepgrow-root-old","index-deepgrow-root-new","index-deepgrow-deep-old","index-deepgrow-deep-new","index-deepgrow-mass-prep","index-deepgrow-mass","index-deepgrow-limit-refuse"):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"unlink-many-{mode}-{n}" for mode in ("success","reuse","recover-old","recover-new") for n in (1,2,3)):
        get_native(root/"ntfs3.ko")
    elif kind in ("index-nr-prep","index-nr-large-prep") or kind in tuple(f"index-nr-{mode}-{n}" for mode in ("success","recover-old","recover-new") for n in range(1,12)) or kind in tuple(f"index-nr-bench-{variant}-{n}" for variant in ("rust","native") for n in (3,8,11)):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"bulk-{mode}-{old}-{new}" for mode in ("pwrite","truncate","append","overwrite","recover-old","recover-new") for old in range(1,5) for new in range(5,13)):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"large-life-{mode}-{prefix}-{n}-{keep}" for mode in ("same","append","tail","zero","zero-trunc","realloc","recover-old","recover-same","recover-tail","recover-zero") for prefix in range(1,5) for n in range(5,13) for keep in range(1,n+1)):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"promote-{mode}-{old}-{new}-{frag}" for mode in ("pwrite","truncate","append","newfile","recover-old","recover-new") for old in (0,*range(5,12)) for new in range(max(2,old+1),13) for frag in (0,1) if old or not frag):
        get_native(root/"ntfs3.ko")
    elif kind in ("bulk-bench-baseline","bulk-bench-batch","bulk-bench-native","bulk-bench-steps","bulk-bench-baseline-write","bulk-bench-batch-write","bulk-bench-native-write","bulk-bench-prior-write"):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"small-write-bench-{v}-{i}" for v in ("prior","serial","batch","native") for i in range(1,7)):
        get_native(root/"ntfs3.ko")
    elif kind in ("group-commit-options","group-commit-stress","group-commit-partial","group-commit-recover-old","group-commit-recover-new","group-commit-prime","adaptive-group-stress","adaptive-group-options","adaptive-group-burst") or kind in tuple(f"group-commit-bench-{v}-{w}-{i}" for v in ("prior","grouped","native","staticprior","staticnew","adaptive") for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32)):
        get_native(root/"ntfs3.ko")
    elif kind in ("fragment-write-prep","fragment-write-init","fragment-write-recover","fragment-write-options","fragment-write-partial","fragment-write-read-partial","fragment-write-read-options") or kind in tuple(f"fragment-write-bench-{v}-{i}" for v in ("prior","serial","grouped","native","readprior","readgroup") for i in (1,4,16,32)):
        get_native(root/"ntfs3.ko")
    elif kind in tuple(f"unlink-large-{mode}-{n}-{pattern}" for mode in ("success","reuse","recover-old","recover-new","refuse-wide","refuse-cap","native-prep") for n in range(4,13) for pattern in (0,1,2)):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-bench-prep","redo-bench-sync","redo-bench-async","redo-bench-native","redo-bench-coalesce","redo-bench-fence","redo-bench-both","redo-bench-batch","redo-bench-overlap","redo-bench-mixbase","redo-bench-mixoverlap","redo-bench-mixnative","redo-bench-merge","redo-bench-mixmerge","redo-bench-borrow","redo-bench-mixborrow","redo-bench-fua","redo-bench-mixfua"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-group-options","redo-group-recover-new","redo-group-recover-old","redo-group-nonadj","redo-group-different","redo-group-solo","redo-group-bench-ungrouped","redo-group-bench-static","redo-group-bench-adaptive","redo-group-bench-native","redo-group-bench-overlapstatic","redo-group-bench-overlapadaptive","redo-group-bench-mergestatic","redo-group-bench-mergeadaptive","redo-group-bench-borrowstatic","redo-group-bench-borrowadaptive","redo-group-bench-fuastatic","redo-group-bench-fuaadaptive"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-log-bio-clean","redo-log-bio-warm-epoch"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-m7-clean","redo-m7-coalesce","redo-m7-recover","redo-m7-pressure","redo-m8-clean","redo-m9-clean","redo-m10-clean"):
        get_native(root/"ntfs3.ko")
    if kind=="redo-m5-recover-max":
        get_native(root/"ntfs3.ko")
    if kind=="redo-m4-clean":
        get_native(root/"ntfs3.ko")
    if kind in ("redo-m3-clean","redo-m3-recover-success","redo-m3-recover-worker"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-m2-init","redo-m2-recover-old","redo-m2-recover-new"):
        get_native(root/"ntfs3.ko")
    if kind=="redo-replay-warm":
        get_native(root/"ntfs3.ko")
    if kind in ("redo-tail-warm","redo-tail-empty-recover"):
        get_native(root/"ntfs3.ko")
    if kind in tuple("epoch-queue-bench-"+m+"-"+w for m in ("v3","pair","queue","queuebio","queuemulti","native") for w in ("small","wide4","wide8","multi","serial")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("packed-bench-"+m+"-"+w for m in ("fixed","packed","highwater","fuse","highfuse","native") for w in ("small","wide4","wide8","multi","serial")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-epoch-queue-"+m for m in ("options","clean","large","multi-clean","control","serial","recover-new","recover-old","recover-multi-new")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-multibio-queue-"+m for m in ("options","clean","large","multi-clean","control","serial","recover-new","recover-old","recover-multi-new")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-"+m for m in ("options","clean","large","multi-clean","control","serial","recover-new","recover-old","recover-multi-new")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("packed-adaptive-bench-"+m+"-"+w for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("packed-final-dsync-bench-"+m+"-"+w for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-adaptive-"+m for m in ("options","clean","aligned","multi-clean","control","adapt-serial")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-partial-"+m for m in ("options","clean","aligned","rmw","multi-clean","control","serial","recover-new","recover-old","recover-multi-new")):
        get_native(root/"ntfs3.ko")
    if kind in TUNED_BENCH_KINDS:
        get_native(root/"ntfs3.ko")
    if kind in SHADOW_BENCH_KINDS:
        get_native(root/"ntfs3.ko")
    if kind=="redo-packed-shadow-crc-compat-old":
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-shadow-"+m for m in SHADOW_NATIVE):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-packed-shadow-max-options","redo-packed-shadow-max-recover"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-packed-pool-joint-max-options","redo-packed-pool-joint-max-recover"):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-packed-joint-max-options","redo-packed-joint-max-recover"):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-joint-"+m for m in ('options','clean','warm','recover-prior','recover-new','recover-multi-new')):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-pool-"+m for m in ('options', 'normal', 'wrap-prep', 'recover-wrap-prior', 'recover-wrap-new', 'recover-wide-new', 'recover-max-old', 'recover-max-new')):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-fuse-"+m for m in ('options', 'clean', 'warm', 'recover-prior', 'recover-new', 'recover-multi-prior', 'recover-multi-new', 'recover-single-prior', 'recover-single-new')):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-packed-high-"+m for m in ("options","clean","large","multi-clean","control","serial","recover-new","recover-old","recover-multi-new")):
        get_native(root/"ntfs3.ko")
    if kind in ("redo-multibio-max-prep","redo-multibio-max-recover"):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-multiowner-"+m for m in ("prep","options","recover-new","recover-old","clean","control","stress")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-multiowner-bundle-"+m for m in ("options","recover-new","recover-old","clean","control","stress")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-epoch-"+m for m in ("options","recover-new","recover-old","clean","overlap-control")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("multiowner-bench-"+m for m in ("v3","group","bundle","native")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("redo-epoch-bundle-"+m for m in ("options","recover-new","recover-old","clean","overlap-control","large")):
        get_native(root/"ntfs3.ko")
    if kind in tuple("epoch-bench-"+m for m in ("v2","v3","group","native","bundle")):
        get_native(root/"ntfs3.ko")
    # Python only orchestrates cpio; no host filesystem mounts or device nodes.
    listing=b"".join(os.fsencode(str(p.relative_to(root)))+b"\0"
                     for p in sorted(root.rglob("*")))
    archive=guest/(kind+".cpio.gz")
    with archive.open("xb") as f:
        cp=sp.Popen(["cpio","--null","-o","--format=newc"],cwd=root,stdin=sp.PIPE,stdout=sp.PIPE)
        gz=sp.Popen(["gzip","-1"],stdin=cp.stdout,stdout=f)
        cp.stdout.close()
        cp.communicate(listing)
        if cp.returncode or gz.wait():
            raise RuntimeError("initramfs packing failed")
    return archive

def qemu(archive, paths, log, writable=False, fault_config=None, cut_marker=None, logical_sector=512, completed_marker=None, guest_cpu=None):
    for p in paths:
        regular(p)
        if not p.resolve().is_relative_to(ROOT):
            raise RuntimeError("Image must be inside this experimental checkout")
    # RW is confined to fresh regular clones in the same private temporary
    # directory as the purpose-built guest archive. Never take a device path.
    expected={"alloc-prep-cross.cpio.gz":1,"linkwc-smoke.cpio.gz":1,"linkwc-add-init.cpio.gz":1,"linkwc-add-fail.cpio.gz":1,"linkwc-remove-fail.cpio.gz":1,"linkwc-recovery-fail.cpio.gz":1,"linkwc-one.cpio.gz":1,"linkwc-two.cpio.gz":1,"index-deepgrow-limit-prep.cpio.gz":1,"index-deepgrow-limit-refuse.cpio.gz":1,"index-deepgrow-mass-prep.cpio.gz":1,"index-deepgrow-mass.cpio.gz":1,"index-deepgrow-root-base.cpio.gz":1,"index-deepgrow-deep-base.cpio.gz":1,"index-deepgrow-root-success.cpio.gz":1,"index-deepgrow-deep-success.cpio.gz":1,"index-deepgrow-root-fail.cpio.gz":1,"index-deepgrow-deep-fail.cpio.gz":1,"index-deepgrow-recovery-fail.cpio.gz":1,"index-deepgrow-recovery-refuse.cpio.gz":1,"index-deepgrow-root-old.cpio.gz":1,"index-deepgrow-root-new.cpio.gz":1,"index-deepgrow-deep-old.cpio.gz":1,"index-deepgrow-deep-new.cpio.gz":1,"index-deepgrow-root-refuse.cpio.gz":1,"index-deepgrow-deep-refuse.cpio.gz":1,"index-separator-recovery-refuse.cpio.gz":1,"index-separator-base.cpio.gz":1,"index-separator-success.cpio.gz":1,"index-separator-resize-fail.cpio.gz":1,"index-separator-rename-fail.cpio.gz":1,"index-separator-recovery-fail.cpio.gz":1,"index-separator-old.cpio.gz":1,"index-separator-grown.cpio.gz":1,"index-separator-renamed.cpio.gz":1,"index-separator-boundary-refuse.cpio.gz":1,"index-separator-key-refuse.cpio.gz":1,"mft-count-prepare.cpio.gz":1,"mft-count-rw.cpio.gz":1,"index-geometry-rw.cpio.gz":2,"metadata-prepare.cpio.gz":1,"metadata-rw.cpio.gz":1,"linkw-smoke.cpio.gz":1,"linkw-add-init.cpio.gz":1,"linkw-add-fail.cpio.gz":1,"linkw-remove-fail.cpio.gz":1,"linkw-recovery-fail.cpio.gz":1,"linkw-one.cpio.gz":1,"linkw-two.cpio.gz":1,"index-crossleaf-last-prep.cpio.gz":1,"index-crossleaf-last-refuse.cpio.gz":1,"index-crossleaf-full-prep.cpio.gz":1,"index-crossleaf-full-refuse.cpio.gz":1,"index-crossleaf-success.cpio.gz":1,"index-crossleaf-fail.cpio.gz":1,"index-crossleaf-recovery-fail.cpio.gz":1,"index-crossleaf-recovery-refuse.cpio.gz":1,"index-crossleaf-old.cpio.gz":1,"index-crossleaf-new.cpio.gz":1,"index-crossleaf-refuse.cpio.gz":1,"index-dir-grow.cpio.gz":1,"index-dir-nonempty-prep.cpio.gz":1,"index-dir-nonempty-refuse.cpio.gz":1,"index-dir-recovery-refuse.cpio.gz":1,"index-dir-base.cpio.gz":1,"index-dir-mkdir-only.cpio.gz":1,"index-dir-success.cpio.gz":1,"index-dir-mkdir-fail.cpio.gz":1,"index-dir-rename-fail.cpio.gz":1,"index-dir-rmdir-fail.cpio.gz":1,"index-dir-recovery-fail.cpio.gz":1,"index-dir-empty.cpio.gz":1,"index-dir-present.cpio.gz":1,"index-dir-renamed.cpio.gz":1,"timesw-init.cpio.gz":1,"timesw-smoke.cpio.gz":1,"timesw-fail.cpio.gz":1,"timesw-recovery-fail.cpio.gz":1,"timesw-recover-old.cpio.gz":1,"timesw-recover-new.cpio.gz":1,"index-split-prep.cpio.gz":1,"index-split-base.cpio.gz":1,"index-split-success.cpio.gz":1,"index-split-fail.cpio.gz":1,"index-split-recovery-fail.cpio.gz":1,"index-split-old.cpio.gz":1,"index-split-new.cpio.gz":1,"index-split-refuse.cpio.gz":1,"index-promote-prep.cpio.gz":1,"index-promote-base.cpio.gz":1,"index-promote-success.cpio.gz":1,"index-promote-fail.cpio.gz":1,"index-promote-recovery-fail.cpio.gz":1,"index-promote-old.cpio.gz":1,"index-promote-new.cpio.gz":1,"index-promote-refuse.cpio.gz":1,"audit-init-refuse.cpio.gz":1,"audit-clean-refuse.cpio.gz":1,"audit-recovery-refuse.cpio.gz":1,"audit-cut-create.cpio.gz":1,"audit-recover-old.cpio.gz":1,"index-deep-prep.cpio.gz":1,"index-deep-base.cpio.gz":1,"index-deep-success.cpio.gz":1,"index-deep-fail.cpio.gz":1,"index-deep-old.cpio.gz":1,"index-deep-new.cpio.gz":1,"index-name-init.cpio.gz":1,"index-name-rename-fail.cpio.gz":1,"index-name-unlink-fail.cpio.gz":1,"index-name-recovery-fail.cpio.gz":1,"index-name-old.cpio.gz":1,"index-name-rename-new.cpio.gz":1,"index-name-unlink-new.cpio.gz":1,"index-resize-init.cpio.gz":1,"index-resize-fail.cpio.gz":1,"index-resize-recovery-fail.cpio.gz":1,"index-resize-old.cpio.gz":1,"index-resize-new.cpio.gz":1,"index-resize-refuse.cpio.gz":1,"index-create-prep.cpio.gz":1,"index-create-base.cpio.gz":1,"index-create-success.cpio.gz":1,"index-create-fail.cpio.gz":1,"index-create-recovery-fail.cpio.gz":1,"index-create-old.cpio.gz":1,"index-create-new.cpio.gz":1,"index-create-refuse.cpio.gz":1,"index-create-recovery-refuse.cpio.gz":1,"hardlinks-link.cpio.gz":1,"hardlinks-prepare.cpio.gz":1,"statfs-rw.cpio.gz":1,"alloc-prep.cpio.gz":1,"streams-rw.cpio.gz":1,"large-runs-prepare.cpio.gz":1,"large-runs-rw.cpio.gz":1,"journalfrag.cpio.gz":1,"journalbench.cpio.gz":2,"prepare-dirperf.cpio.gz":1,"link-prepare.cpio.gz":1,"prepare.cpio.gz":1,"attrlist-prepare.cpio.gz":1,"mftlist-rw-refuse.cpio.gz":1,"sector-rw-refuse.cpio.gz":1,"dirlist-rw-refuse.cpio.gz":1,"rw.cpio.gz":4,"fault.cpio.gz":1,"faultpart.cpio.gz":1,
              "journal-init.cpio.gz":1,"journal-fail.cpio.gz":1,"journal-read-fail.cpio.gz":1,
              "journal-recovery-fail.cpio.gz":1,"journal-recover.cpio.gz":1,
              "resident-init.cpio.gz":1,"resident-fail.cpio.gz":1,
              "resident-recovery-fail.cpio.gz":1,"resident-recover-old.cpio.gz":1,
              "resident-recover-new.cpio.gz":1,"ns-prep.cpio.gz":1,"metaprep.cpio.gz":1,"metabench.cpio.gz":2,
              "create-init.cpio.gz":1,"create-fail.cpio.gz":1,
              "create-recovery-fail.cpio.gz":1,"create-recover-old.cpio.gz":1,"create-recover-new.cpio.gz":1,
              "resize-init.cpio.gz":1,"resize-fail.cpio.gz":1,"resize-recovery-fail.cpio.gz":1,
              "resize-recover-old.cpio.gz":1,"resize-recover-new.cpio.gz":1,
              "nameedit-init.cpio.gz":1,"nameedit-rename-fail.cpio.gz":1,"nameedit-unlink-fail.cpio.gz":1,
              "nameedit-recovery-fail.cpio.gz":1,"nameedit-recover-old.cpio.gz":1,
              "nameedit-rename-new.cpio.gz":1,"nameedit-unlink-new.cpio.gz":1,
              "diredit-init.cpio.gz":1,"diredit-mkdir-fail.cpio.gz":1,"diredit-rmdir-fail.cpio.gz":1,
              "diredit-recovery-fail.cpio.gz":1,"diredit-recover-old.cpio.gz":1,
              "diredit-mkdir-new.cpio.gz":1,"diredit-rmdir-new.cpio.gz":1,
              "allocate-init.cpio.gz":1,"allocate-success.cpio.gz":1,"allocate-fail.cpio.gz":1,
              "allocate-recovery-fail.cpio.gz":1,"allocate-recover-old.cpio.gz":1,"allocate-recover-new.cpio.gz":1,
              "allocate-refuse.cpio.gz":1,"allocate-recovery-refuse.cpio.gz":1,
              "moveedit-init.cpio.gz":1,"moveedit-fail.cpio.gz":1,"moveedit-recovery-fail.cpio.gz":1,
              "moveedit-recover-old.cpio.gz":1,"moveedit-recover-new.cpio.gz":1,
              "grow-success.cpio.gz":1,"grow-fail.cpio.gz":1,"grow-shrink-fail.cpio.gz":1,
              "grow-recovery-fail.cpio.gz":1,"grow-recover-old.cpio.gz":1,"grow-recover-new.cpio.gz":1,
              "grow-recover-shrunk.cpio.gz":1,"grow-refuse.cpio.gz":1,"grow-recovery-refuse.cpio.gz":1,
              "free-single.cpio.gz":1,"free-reallocate.cpio.gz":1,"free-success.cpio.gz":1,"free-witness.cpio.gz":1,
              "free-fail.cpio.gz":1,"free-recovery-fail.cpio.gz":1,"free-recover-old.cpio.gz":1,
              "free-recover-empty.cpio.gz":1,"free-refuse.cpio.gz":1,"free-recovery-refuse.cpio.gz":1,"two-prep-adjacent.cpio.gz":1,"two-prep-back.cpio.gz":1,"two-success.cpio.gz":1,"two-adjacent.cpio.gz":1,"two-back.cpio.gz":1,"two-fail.cpio.gz":1,"two-recovery-fail.cpio.gz":1,"two-recover-old.cpio.gz":1,"two-recover-new.cpio.gz":1,"two-refuse.cpio.gz":1,"two-recovery-refuse.cpio.gz":1,"two-back-fail.cpio.gz":1,"two-adj-fail.cpio.gz":1,"two-back-recover-old.cpio.gz":1,"two-back-recover-new.cpio.gz":1,"two-adj-recover-old.cpio.gz":1,"two-adj-recover-new.cpio.gz":1,"mapped-prep3.cpio.gz":1,"mapped-prep4.cpio.gz":1,"mapped-two.cpio.gz":1,"mapped-three.cpio.gz":1,"mapped-four.cpio.gz":1,"mapped-fail.cpio.gz":1,"mapped-shrink-fail.cpio.gz":1,"mapped-three-fail.cpio.gz":1,"mapped-four-fail.cpio.gz":1,"mapped-recovery-fail.cpio.gz":1,"mapped-recover-old.cpio.gz":1,"mapped-recover-new.cpio.gz":1,"mapped-recover-shrunk.cpio.gz":1,"mapped-three-recover-old.cpio.gz":1,"mapped-three-recover-new.cpio.gz":1,"mapped-four-recover-old.cpio.gz":1,"mapped-four-recover-new.cpio.gz":1,"mapped-refuse.cpio.gz":1,"mapped-recovery-refuse.cpio.gz":1,"many-prep-forward.cpio.gz":1,"many-prep-back.cpio.gz":1,"many-adjacent.cpio.gz":1,"many-forward.cpio.gz":1,"many-back.cpio.gz":1,"many-fail.cpio.gz":1,"many-back-fail.cpio.gz":1,"many-recovery-fail.cpio.gz":1,"many-recover-old.cpio.gz":1,"many-recover-new.cpio.gz":1,"many-back-recover-old.cpio.gz":1,"many-back-recover-new.cpio.gz":1,"many-refuse.cpio.gz":1,"many-recovery-refuse.cpio.gz":1,"release-zero-2.cpio.gz":1,"release-zero-3.cpio.gz":1,"release-zero-4.cpio.gz":1,"release-zero-trunc-2.cpio.gz":1,"release-zero-trunc-3.cpio.gz":1,"release-zero-trunc-4.cpio.gz":1,"release-reallocate-2.cpio.gz":1,"release-reallocate-3.cpio.gz":1,"release-reallocate-4.cpio.gz":1,"release-tail-2.cpio.gz":1,"release-tail-3.cpio.gz":1,"release-tail-4.cpio.gz":1,"release-recover-old-2.cpio.gz":1,"release-recover-old-3.cpio.gz":1,"release-recover-old-4.cpio.gz":1,"release-recover-zero-2.cpio.gz":1,"release-recover-zero-3.cpio.gz":1,"release-recover-zero-4.cpio.gz":1,"release-recover-tail-2.cpio.gz":1,"release-recover-tail-3.cpio.gz":1,"release-recover-tail-4.cpio.gz":1,"release-zero-fail-2.cpio.gz":1,"release-zero-fail-3.cpio.gz":1,"release-zero-fail-4.cpio.gz":1,"release-tail-fail-2.cpio.gz":1,"release-tail-fail-3.cpio.gz":1,"release-tail-fail-4.cpio.gz":1,"release-recovery-fail-2.cpio.gz":1,"release-recovery-fail-3.cpio.gz":1,"release-recovery-fail-4.cpio.gz":1,"release-refuse-zero-2.cpio.gz":1,"release-refuse-zero-3.cpio.gz":1,"release-refuse-zero-4.cpio.gz":1,"release-refuse-tail-2.cpio.gz":1,"release-refuse-tail-3.cpio.gz":1,"release-refuse-tail-4.cpio.gz":1,"release-refuse-wide-zero-2.cpio.gz":1,"release-refuse-wide-zero-3.cpio.gz":1,"release-refuse-wide-zero-4.cpio.gz":1,"release-refuse-wide-tail-2.cpio.gz":1,"release-refuse-wide-tail-3.cpio.gz":1,"release-refuse-wide-tail-4.cpio.gz":1,"release-recovery-refuse-2.cpio.gz":1,"release-recovery-refuse-3.cpio.gz":1,"release-recovery-refuse-4.cpio.gz":1}
    unlink_modes=("success","reuse","fail","recovery-fail","recover-old","recover-new","refuse","refuse-wide","recovery-refuse")
    expected.update({f"unlink-many-{mode}-{n}.cpio.gz":1 for mode in unlink_modes for n in (1,2,3)})
    unlink_faults=tuple(f"unlink-many-{mode}-{n}.cpio.gz" for mode in ("fail","recovery-fail") for n in (1,2,3))
    index_nr_modes=("init","success","fail","recovery-fail","recover-old","recover-new","refuse","refuse-separator","refuse-wide","recovery-refuse")
    expected.update({f"index-nr-{mode}-{n}.cpio.gz":1 for mode in index_nr_modes for n in range(1,12)})
    expected["index-nr-refuse-cap-12.cpio.gz"]=1
    expected["index-nr-large-prep.cpio.gz"]=1
    expected.update({f"index-nr-bench-{variant}-{n}.cpio.gz":1 for variant in ("rust","native") for n in (3,8,11)})
    expected["index-nr-prep.cpio.gz"]=1
    unlink_faults+=tuple(f"index-nr-{mode}-{n}.cpio.gz" for mode in ("fail","recovery-fail") for n in range(1,12))
    bulk_modes=("pwrite","truncate","append","overwrite","fail","recovery-fail","recover-old","recover-new","refuse","recovery-refuse")
    expected.update({f"bulk-{mode}-{old}-{new}.cpio.gz":1 for mode in bulk_modes for old in range(1,5) for new in range(5,13)})
    unlink_faults+=tuple(f"bulk-{mode}-{old}-{new}.cpio.gz" for mode in ("fail","recovery-fail") for old in range(1,5) for new in range(5,13))
    life_modes=("same","append","tail","zero","zero-trunc","realloc","fail-same","fail-tail","fail-zero","recovery-fail","recover-old","recover-same","recover-tail","recover-zero","refuse-same","refuse-tail","refuse-zero","refuse-wide-tail","refuse-wide-zero","recovery-refuse")
    expected.update({f"large-life-{mode}-{prefix}-{n}-{keep}.cpio.gz":1 for mode in life_modes for prefix in range(1,5) for n in range(5,13) for keep in range(1,n+1)})
    unlink_faults+=tuple(f"large-life-{mode}-{prefix}-{n}-{keep}.cpio.gz" for mode in ("fail-same","fail-tail","fail-zero","recovery-fail") for prefix in range(1,5) for n in range(5,13) for keep in range(1,n+1))
    promo_modes=("pwrite","truncate","append","newfile","fail","recovery-fail","recover-old","recover-new","refuse","recovery-refuse")
    expected.update({f"promote-{mode}-{old}-{new}-{frag}.cpio.gz":1 for mode in promo_modes for old in (0,*range(5,12)) for new in range(max(2,old+1),13) for frag in (0,1) if old or not frag})
    unlink_faults+=tuple(f"promote-{mode}-{old}-{new}-{frag}.cpio.gz" for mode in ("fail","recovery-fail") for old in (0,*range(5,12)) for new in range(max(2,old+1),13) for frag in (0,1) if old or not frag)
    expected.update({f"bulk-bench-{kind}.cpio.gz":1 for kind in ("baseline","batch","native","steps","baseline-write","batch-write","native-write","prior-write")})
    expected.update({f"small-write-bench-{v}-{i}.cpio.gz":1 for v in ("prior","serial","batch","native") for i in range(1,7)})
    expected.update({f"group-commit-bench-{v}-{w}-{i}.cpio.gz":1 for v in ("prior","grouped","native","staticprior","staticnew","adaptive") for w in ("pair","solo","nonadj","different","sync") for i in (1,4,16,32)})
    expected.update({f"group-commit-{mode}.cpio.gz":1 for mode in ("options","fail","success-cut","stress","partial","recover-old","recover-new","prime")})
    expected.update({f"adaptive-group-{mode}.cpio.gz":1 for mode in ("options","fail","success-cut","stress","burst")})
    unlink_faults+=("group-commit-fail.cpio.gz","group-commit-success-cut.cpio.gz","adaptive-group-fail.cpio.gz","adaptive-group-success-cut.cpio.gz")
    expected.update({f"fragment-write-bench-{v}-{i}.cpio.gz":1 for v in ("prior","serial","grouped","native","readprior","readgroup") for i in (1,4,16,32)})
    expected.update({f"fragment-write-{mode}.cpio.gz":1 for mode in ("prep","init","fail","recover","recovery-fail","refuse","options","partial","old-read-fail","read-write-fail","read-partial","read-options")})
    unlink_faults+=("fragment-write-fail.cpio.gz","fragment-write-recovery-fail.cpio.gz",
                    "fragment-write-old-read-fail.cpio.gz","fragment-write-read-write-fail.cpio.gz")
    expected.update({f"unlink-large-{mode}-{n}-{pattern}.cpio.gz":1 for mode in ("success","reuse","fail","recovery-fail","recover-old","recover-new","refuse","refuse-wide","recovery-refuse") for n in range(4,12) for pattern in (0,1,2)})
    expected.update({f"unlink-large-native-prep-{n}-2.cpio.gz":1 for n in range(4,12)})
    expected.update({f"unlink-large-refuse-cap-12-{pattern}.cpio.gz":1 for pattern in (0,1,2)})
    unlink_faults+=tuple(f"unlink-large-{mode}-{n}-{pattern}.cpio.gz" for mode in ("fail","recovery-fail") for n in range(4,12) for pattern in (0,1,2))
    expected.update({f"redo-bench-{mode}.cpio.gz":1 for mode in ("prep","sync","async","native","coalesce","fence","both","batch","overlap","mixbase","mixoverlap","mixnative","merge","mixmerge","borrow","mixborrow","fua","mixfua")})
    expected.update({f"redo-group-{mode}.cpio.gz":1 for mode in ("options","cut","fail","recover-new","recover-old","nonadj","different","solo","bench-ungrouped","bench-static","bench-adaptive","bench-native","bench-overlapstatic","bench-overlapadaptive","bench-mergestatic","bench-mergeadaptive","bench-borrowstatic","bench-borrowadaptive","bench-fuastatic","bench-fuaadaptive")})
    unlink_faults+=("redo-group-fail.cpio.gz",)
    expected.update({f"multiowner-bench-{mode}.cpio.gz":1 for mode in ("v3","group","bundle","native")})
    expected.update({f"epoch-bench-{mode}.cpio.gz":1 for mode in ("v2","v3","group","native","bundle")})
    expected.update({f"redo-replay-{mode}.cpio.gz":1 for mode in ("warm","warm-home-fail","recover-flush-fail")})
    expected.update({f"redo-tail-{mode}.cpio.gz":1 for mode in ("warm","empty-fail","empty-recover")})
    unlink_faults+=("redo-tail-warm.cpio.gz","redo-tail-empty-fail.cpio.gz")
    unlink_faults+=tuple(f"redo-replay-{mode}.cpio.gz" for mode in ("warm","warm-home-fail","recover-flush-fail"))
    expected.update({f"epoch-queue-bench-{m}-{w}.cpio.gz":1 for m in ("v3","pair","queue","queuebio","queuemulti","native") for w in ("small","wide4","wide8","multi","serial")})
    expected.update({f"packed-bench-{m}-{w}.cpio.gz":1 for m in ("fixed","packed","highwater","fuse","highfuse","native") for w in ("small","wide4","wide8","multi","serial")})
    expected.update({f"redo-epoch-queue-{mode}.cpio.gz":1 for mode in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")})
    unlink_faults+=tuple(f"redo-epoch-queue-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure"))
    expected.update({f"redo-multibio-max-{mode}.cpio.gz":1 for mode in ("prep","cut","recover")})
    expected.update({f"redo-multibio-queue-{mode}.cpio.gz":1 for mode in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")})
    unlink_faults+=tuple(f"redo-multibio-queue-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure"))
    expected.update({f"redo-packed-{mode}.cpio.gz":1 for mode in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")})
    unlink_faults+=tuple(f"redo-packed-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure"))
    expected.update({f"packed-adaptive-bench-{m}-{w}.cpio.gz":1 for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")})
    expected.update({f"packed-final-dsync-bench-{m}-{w}.cpio.gz":1 for m in ("single","static","adaptive","fusedadaptive","poolbatch","native") for w in ("small","wide8","partial","serial","serial4k")})
    expected.update({f"redo-packed-adaptive-{mode}.cpio.gz":1 for mode in ("options","clean","aligned","multi-clean","control","adapt-serial")})
    expected.update({f"redo-packed-partial-{mode}.cpio.gz":1 for mode in ("options","clean","aligned","rmw","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","recover-multi-new")})
    expected.update({f"redo-packed-joint-max-{mode}.cpio.gz":1 for mode in ("options","cut","recover")})
    expected.update({f"{kind}.cpio.gz":1 for kind in TUNED_BENCH_KINDS})
    expected.update({f"{kind}.cpio.gz":1 for kind in SHADOW_BENCH_KINDS})
    expected["redo-packed-shadow-crc-compat-old.cpio.gz"]=1
    expected["redo-packed-shadow-crc-cpu-cut.cpio.gz"]=1
    expected.update({f"redo-packed-shadow-{mode}.cpio.gz":1 for mode in SHADOW_MODES})
    unlink_faults+=tuple(f"redo-packed-shadow-{mode}.cpio.gz" for mode in SHADOW_FAULTS)
    expected.update({f"redo-packed-shadow-max-{mode}.cpio.gz":1 for mode in ("options","cut","recover")})
    expected.update({f"redo-packed-pool-joint-max-{mode}.cpio.gz":1 for mode in ("options","cut","recover")})
    expected.update({f"redo-packed-joint-{mode}.cpio.gz":1 for mode in ('options','clean','cut','multi-cut','home-fail','payload-fail','firstflush-fail','tail-fail','cert-fail','secondflush-fail','warm','recover-prior','recover-new','recover-multi-new')})
    unlink_faults+=tuple(f"redo-packed-joint-{mode}.cpio.gz" for mode in ('home-fail','payload-fail','firstflush-fail','tail-fail','cert-fail','secondflush-fail','warm'))
    expected.update({f"redo-packed-pool-{mode}.cpio.gz":1 for mode in ('options', 'normal', 'wrap-prep', 'wrap-cut', 'wrap-fail', 'wrap-postflush', 'wide-cut', 'max-cut', 'max-fail', 'recover-wrap-prior', 'recover-wrap-new', 'recover-wide-new', 'recover-max-old', 'recover-max-new')})
    unlink_faults+=tuple(f"redo-packed-pool-{mode}.cpio.gz" for mode in ('wrap-fail', 'wrap-postflush', 'max-fail'))
    expected.update({f"redo-packed-fuse-{mode}.cpio.gz":1 for mode in ('options', 'clean', 'cut', 'multi-cut', 'single-cut', 'home-fail', 'payload-fail', 'firstflush-fail', 'tail-fail', 'cert-fail', 'secondflush-fail', 'warm', 'recover-prior', 'recover-new', 'recover-multi-prior', 'recover-multi-new', 'recover-single-prior', 'recover-single-new')})
    unlink_faults+=tuple(f"redo-packed-partial-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail"))
    unlink_faults+=tuple(f"redo-packed-fuse-{mode}.cpio.gz" for mode in ('home-fail', 'payload-fail', 'firstflush-fail', 'tail-fail', 'cert-fail', 'secondflush-fail', 'warm'))
    expected.update({f"redo-packed-high-{mode}.cpio.gz":1 for mode in ("options","clean","large","multi-clean","control","serial","cut","multi-cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure","recover-new","recover-old","recover-multi-new")})
    unlink_faults+=tuple(f"redo-packed-high-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","pressure"))
    expected.update({f"redo-multiowner-{mode}.cpio.gz":1 for mode in ("prep","options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","control","stress")})
    unlink_faults+=tuple(f"redo-multiowner-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail"))
    expected.update({f"redo-multiowner-bundle-{mode}.cpio.gz":1 for mode in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","control","stress")})
    unlink_faults+=tuple(f"redo-multiowner-bundle-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail"))
    expected.update({f"redo-epoch-{mode}.cpio.gz":1 for mode in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","overlap-control")})
    unlink_faults+=tuple(f"redo-epoch-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail"))
    expected.update({f"redo-epoch-bundle-{mode}.cpio.gz":1 for mode in ("options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","overlap-control","large")})
    unlink_faults+=tuple(f"redo-epoch-bundle-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail"))
    expected.update({f"redo-log-bio-{mode}.cpio.gz":1 for mode in ("clean","max-cut","payload-fail","marker-fail","postflush-fail","warm-retry","multi-cut","warm-epoch")})
    unlink_faults+=tuple(f"redo-log-bio-{mode}.cpio.gz" for mode in ("payload-fail","marker-fail","postflush-fail","warm-retry","warm-epoch"))
    expected.update({f"redo-m10-{mode}.cpio.gz":1 for mode in ("clean","max-cut","payload-fail","marker-fail","preflush-fail","postflush-fail","group-cut")})
    unlink_faults+=("redo-m10-payload-fail.cpio.gz","redo-m10-marker-fail.cpio.gz","redo-m10-preflush-fail.cpio.gz","redo-m10-postflush-fail.cpio.gz")
    expected.update({f"redo-m9-{mode}.cpio.gz":1 for mode in ("clean","max-cut","payload-fail","group-cut")})
    unlink_faults+=("redo-m9-payload-fail.cpio.gz",)
    expected.update({f"redo-m8-{mode}.cpio.gz":1 for mode in ("clean","cut","worker-fail")})
    unlink_faults+=("redo-m8-worker-fail.cpio.gz",)
    expected.update({f"redo-m7-{mode}.cpio.gz":1 for mode in ("clean","coalesce","cut","worker-fail","recover","pressure","pressure-fail")})
    unlink_faults+=("redo-m7-worker-fail.cpio.gz","redo-m7-pressure-fail.cpio.gz")
    expected.update({f"redo-m5-{mode}.cpio.gz":1 for mode in ("max-cut","payload-fail","recover-max")})
    unlink_faults+=("redo-m5-max-cut.cpio.gz","redo-m5-payload-fail.cpio.gz")
    expected.update({f"redo-m4-{mode}.cpio.gz":1 for mode in ("fence-cut","worker-fail","clean")})
    unlink_faults+=("redo-m4-fence-cut.cpio.gz","redo-m4-worker-fail.cpio.gz")
    expected.update({f"redo-m3-{mode}.cpio.gz":1 for mode in ("clean","success-cut","worker-fail","recover-success","recover-worker")})
    unlink_faults+=("redo-m3-success-cut.cpio.gz","redo-m3-worker-fail.cpio.gz")
    expected.update({f"redo-m2-{mode}.cpio.gz":1 for mode in ("init","fail","recover-old","recover-new")})
    unlink_faults+=("redo-m2-fail.cpio.gz",)
    if writable and (expected.get(archive.name)!=len(paths) or
                     any(p.resolve().parent!=archive.resolve().parent for p in paths)):
        raise RuntimeError("Unsafe writable guest request")
    if fault_config is not None:
        write_fault=writable and archive.name in ("linkwc-add-fail.cpio.gz","linkwc-remove-fail.cpio.gz","linkwc-recovery-fail.cpio.gz","audit-cut-create.cpio.gz","fault.cpio.gz","faultpart.cpio.gz","journal-fail.cpio.gz","journal-read-fail.cpio.gz","journal-recovery-fail.cpio.gz","resident-fail.cpio.gz","resident-recovery-fail.cpio.gz","create-fail.cpio.gz","create-recovery-fail.cpio.gz","resize-fail.cpio.gz","resize-recovery-fail.cpio.gz","nameedit-rename-fail.cpio.gz","nameedit-unlink-fail.cpio.gz","nameedit-recovery-fail.cpio.gz","diredit-mkdir-fail.cpio.gz","diredit-rmdir-fail.cpio.gz","diredit-recovery-fail.cpio.gz","allocate-fail.cpio.gz","allocate-recovery-fail.cpio.gz","moveedit-fail.cpio.gz","moveedit-recovery-fail.cpio.gz","grow-fail.cpio.gz","grow-shrink-fail.cpio.gz","grow-recovery-fail.cpio.gz","free-witness.cpio.gz","free-fail.cpio.gz","free-recovery-fail.cpio.gz","index-create-fail.cpio.gz","index-create-recovery-fail.cpio.gz","index-resize-fail.cpio.gz","index-resize-recovery-fail.cpio.gz","index-name-rename-fail.cpio.gz","index-name-unlink-fail.cpio.gz","index-name-recovery-fail.cpio.gz","index-deep-fail.cpio.gz","index-promote-fail.cpio.gz","index-promote-recovery-fail.cpio.gz","index-split-fail.cpio.gz","index-split-recovery-fail.cpio.gz","timesw-fail.cpio.gz","timesw-recovery-fail.cpio.gz","index-dir-mkdir-fail.cpio.gz","index-dir-rename-fail.cpio.gz","index-dir-rmdir-fail.cpio.gz","index-dir-recovery-fail.cpio.gz","index-crossleaf-fail.cpio.gz","index-crossleaf-recovery-fail.cpio.gz","linkw-add-fail.cpio.gz","linkw-remove-fail.cpio.gz","linkw-recovery-fail.cpio.gz","two-fail.cpio.gz","two-recovery-fail.cpio.gz","two-back-fail.cpio.gz","two-adj-fail.cpio.gz","mapped-fail.cpio.gz","mapped-shrink-fail.cpio.gz","mapped-three-fail.cpio.gz","mapped-four-fail.cpio.gz","mapped-recovery-fail.cpio.gz","many-fail.cpio.gz","many-back-fail.cpio.gz","many-recovery-fail.cpio.gz","release-zero-fail-2.cpio.gz","release-zero-fail-3.cpio.gz","release-zero-fail-4.cpio.gz","release-tail-fail-2.cpio.gz","release-tail-fail-3.cpio.gz","release-tail-fail-4.cpio.gz","release-recovery-fail-2.cpio.gz","release-recovery-fail-3.cpio.gz","release-recovery-fail-4.cpio.gz","index-separator-resize-fail.cpio.gz","index-separator-rename-fail.cpio.gz","index-separator-recovery-fail.cpio.gz","index-deepgrow-root-fail.cpio.gz","index-deepgrow-deep-fail.cpio.gz","index-deepgrow-recovery-fail.cpio.gz")
        write_fault=write_fault or (writable and archive.name in unlink_faults)
        read_fault=not writable and archive.name in ("readfault.cpio.gz","readfault-once.cpio.gz","mftfault.cpio.gz","readspan-fault.cpio.gz","readspan-once.cpio.gz")
        if not (write_fault or read_fault) or fault_config.resolve().parent!=archive.resolve().parent:
            raise RuntimeError("Fault-injection guard")
    if fault_config is not None:
        regular(fault_config)
    args=["qemu-system-x86_64","-smp","2","-m","768","-nodefaults",
          "-display","none","-serial","stdio","-monitor","none","-net","none",
          "-no-reboot","-kernel",str(KERNEL),"-initrd",str(archive),
          "-append","console=ttyS0 rdinit=/init panic=3 loglevel=5"]
    if guest_cpu is not None:
        if archive.name!="redo-packed-shadow-crc-cpu-cut.cpio.gz" or guest_cpu!="Nehalem-v1":
            raise RuntimeError("Alternate emulated CPU only in exact CRC correctness guest")
        args+=["-cpu",guest_cpu]
    cpus=os.environ.get("RNTFS_CPUSET")
    if cpus:
        args=["taskset","-c",cpus]+args
    if logical_sector not in (512,1024,2048,4096):raise RuntimeError("Bad logical sector")
    if logical_sector!=512 and archive.name not in ("sector.cpio.gz","sector-rw-refuse.cpio.gz","statfs-geometry.cpio.gz"):raise RuntimeError("Nonstandard sector only in explicit sector suite")
    for i,p in enumerate(paths):
        assert "," not in str(p)
        source=f"blkdebug:{fault_config}:{p}" if fault_config is not None else str(p)
        args+=["-drive",f"if=none,id=d{i},file={source},format=raw,cache=none,readonly={'off' if writable else 'on'}",
               "-device",f"virtio-blk-pci,drive=d{i},logical_block_size={logical_sector},physical_block_size={logical_sector}"]
    if cut_marker is not None and archive.name not in (*tuple(f"redo-packed-shadow-{mode}.cpio.gz" for mode in SHADOW_CUTS),"redo-packed-shadow-crc-cpu-cut.cpio.gz","redo-packed-shadow-max-cut.cpio.gz","redo-packed-pool-joint-max-cut.cpio.gz","redo-packed-pool-wrap-cut.cpio.gz","redo-packed-pool-wrap-fail.cpio.gz","redo-packed-pool-wrap-postflush.cpio.gz","redo-packed-pool-wide-cut.cpio.gz","redo-packed-pool-max-cut.cpio.gz","redo-packed-pool-max-fail.cpio.gz","redo-packed-fuse-cut.cpio.gz","redo-packed-fuse-multi-cut.cpio.gz","redo-packed-fuse-single-cut.cpio.gz","redo-packed-fuse-home-fail.cpio.gz","redo-packed-fuse-payload-fail.cpio.gz","redo-packed-fuse-firstflush-fail.cpio.gz","redo-packed-fuse-tail-fail.cpio.gz","redo-packed-fuse-cert-fail.cpio.gz","redo-packed-fuse-secondflush-fail.cpio.gz","redo-packed-high-cut.cpio.gz","redo-packed-high-multi-cut.cpio.gz","redo-packed-high-payload-fail.cpio.gz","redo-packed-high-marker-fail.cpio.gz","redo-packed-high-postflush-fail.cpio.gz","redo-packed-high-worker-fail.cpio.gz","redo-packed-high-tail-fail.cpio.gz","redo-packed-high-pressure.cpio.gz","redo-packed-cut.cpio.gz","redo-packed-multi-cut.cpio.gz","redo-packed-payload-fail.cpio.gz","redo-packed-marker-fail.cpio.gz","redo-packed-postflush-fail.cpio.gz","redo-packed-worker-fail.cpio.gz","redo-packed-tail-fail.cpio.gz","redo-packed-pressure.cpio.gz","redo-multibio-max-cut.cpio.gz","redo-multibio-queue-cut.cpio.gz","redo-multibio-queue-multi-cut.cpio.gz","redo-multibio-queue-payload-fail.cpio.gz","redo-multibio-queue-marker-fail.cpio.gz","redo-multibio-queue-postflush-fail.cpio.gz","redo-multibio-queue-worker-fail.cpio.gz","redo-multibio-queue-tail-fail.cpio.gz","redo-multibio-queue-pressure.cpio.gz","redo-epoch-queue-cut.cpio.gz","redo-epoch-queue-multi-cut.cpio.gz","redo-epoch-queue-payload-fail.cpio.gz","redo-epoch-queue-marker-fail.cpio.gz","redo-epoch-queue-postflush-fail.cpio.gz","redo-epoch-queue-worker-fail.cpio.gz","redo-epoch-queue-tail-fail.cpio.gz","redo-epoch-queue-pressure.cpio.gz","redo-multiowner-bundle-cut.cpio.gz","redo-multiowner-bundle-payload-fail.cpio.gz","redo-multiowner-bundle-marker-fail.cpio.gz","redo-multiowner-bundle-postflush-fail.cpio.gz","redo-multiowner-bundle-worker-fail.cpio.gz","redo-multiowner-bundle-tail-fail.cpio.gz","redo-multiowner-cut.cpio.gz","redo-multiowner-payload-fail.cpio.gz","redo-multiowner-marker-fail.cpio.gz","redo-multiowner-postflush-fail.cpio.gz","redo-multiowner-worker-fail.cpio.gz","redo-multiowner-tail-fail.cpio.gz","redo-replay-warm-home-fail.cpio.gz","redo-replay-recover-flush-fail.cpio.gz","redo-epoch-bundle-cut.cpio.gz","redo-epoch-bundle-payload-fail.cpio.gz","redo-epoch-bundle-marker-fail.cpio.gz","redo-epoch-bundle-postflush-fail.cpio.gz","redo-epoch-bundle-worker-fail.cpio.gz","redo-epoch-bundle-tail-fail.cpio.gz","redo-epoch-cut.cpio.gz","redo-epoch-payload-fail.cpio.gz","redo-epoch-marker-fail.cpio.gz","redo-epoch-postflush-fail.cpio.gz","redo-epoch-worker-fail.cpio.gz","redo-epoch-tail-fail.cpio.gz","redo-m10-max-cut.cpio.gz","redo-m10-group-cut.cpio.gz","redo-m9-max-cut.cpio.gz","redo-m9-group-cut.cpio.gz","redo-m8-cut.cpio.gz","redo-m7-cut.cpio.gz","redo-group-cut.cpio.gz","linkwc-add-fail.cpio.gz","linkwc-remove-fail.cpio.gz","linkwc-recovery-fail.cpio.gz","audit-cut-create.cpio.gz","journal-fail.cpio.gz","journal-read-fail.cpio.gz","journal-recovery-fail.cpio.gz","resident-fail.cpio.gz","resident-recovery-fail.cpio.gz","create-fail.cpio.gz","create-recovery-fail.cpio.gz","resize-fail.cpio.gz","resize-recovery-fail.cpio.gz","nameedit-rename-fail.cpio.gz","nameedit-unlink-fail.cpio.gz","nameedit-recovery-fail.cpio.gz","diredit-mkdir-fail.cpio.gz","diredit-rmdir-fail.cpio.gz","diredit-recovery-fail.cpio.gz","allocate-fail.cpio.gz","allocate-recovery-fail.cpio.gz","moveedit-fail.cpio.gz","moveedit-recovery-fail.cpio.gz","grow-fail.cpio.gz","grow-shrink-fail.cpio.gz","grow-recovery-fail.cpio.gz","free-fail.cpio.gz","free-recovery-fail.cpio.gz","index-create-fail.cpio.gz","index-create-recovery-fail.cpio.gz","index-resize-fail.cpio.gz","index-resize-recovery-fail.cpio.gz","index-name-rename-fail.cpio.gz","index-name-unlink-fail.cpio.gz","index-name-recovery-fail.cpio.gz","index-deep-fail.cpio.gz","index-promote-fail.cpio.gz","index-promote-recovery-fail.cpio.gz","index-split-fail.cpio.gz","index-split-recovery-fail.cpio.gz","timesw-fail.cpio.gz","timesw-recovery-fail.cpio.gz","index-dir-mkdir-fail.cpio.gz","index-dir-rename-fail.cpio.gz","index-dir-rmdir-fail.cpio.gz","index-dir-recovery-fail.cpio.gz","index-crossleaf-fail.cpio.gz","index-crossleaf-recovery-fail.cpio.gz","linkw-add-fail.cpio.gz","linkw-remove-fail.cpio.gz","linkw-recovery-fail.cpio.gz","two-fail.cpio.gz","two-recovery-fail.cpio.gz","two-back-fail.cpio.gz","two-adj-fail.cpio.gz","mapped-fail.cpio.gz","mapped-shrink-fail.cpio.gz","mapped-three-fail.cpio.gz","mapped-four-fail.cpio.gz","mapped-recovery-fail.cpio.gz","many-fail.cpio.gz","many-back-fail.cpio.gz","many-recovery-fail.cpio.gz","release-zero-fail-2.cpio.gz","release-zero-fail-3.cpio.gz","release-zero-fail-4.cpio.gz","release-tail-fail-2.cpio.gz","release-tail-fail-3.cpio.gz","release-tail-fail-4.cpio.gz","release-recovery-fail-2.cpio.gz","release-recovery-fail-3.cpio.gz","release-recovery-fail-4.cpio.gz","index-separator-resize-fail.cpio.gz","index-separator-rename-fail.cpio.gz","index-separator-recovery-fail.cpio.gz","index-deepgrow-root-fail.cpio.gz","index-deepgrow-deep-fail.cpio.gz","index-deepgrow-recovery-fail.cpio.gz","redo-log-bio-max-cut.cpio.gz","redo-log-bio-payload-fail.cpio.gz","redo-log-bio-marker-fail.cpio.gz","redo-log-bio-postflush-fail.cpio.gz","redo-log-bio-warm-retry.cpio.gz","redo-log-bio-multi-cut.cpio.gz","redo-packed-partial-cut.cpio.gz","redo-packed-partial-multi-cut.cpio.gz","redo-packed-partial-payload-fail.cpio.gz","redo-packed-partial-marker-fail.cpio.gz","redo-packed-partial-postflush-fail.cpio.gz","redo-packed-partial-worker-fail.cpio.gz","redo-packed-partial-tail-fail.cpio.gz","redo-packed-joint-cut.cpio.gz","redo-packed-joint-multi-cut.cpio.gz","redo-packed-joint-home-fail.cpio.gz","redo-packed-joint-payload-fail.cpio.gz","redo-packed-joint-firstflush-fail.cpio.gz","redo-packed-joint-tail-fail.cpio.gz","redo-packed-joint-cert-fail.cpio.gz","redo-packed-joint-secondflush-fail.cpio.gz","redo-packed-joint-max-cut.cpio.gz"):
        if archive.name not in unlink_faults:
            raise RuntimeError("Power-cut guard")
    if completed_marker is not None and (not cut_marker or completed_marker!="METADATA_FAULT_SWEEP_COMPLETE"
            or archive.name not in ("linkwc-add-fail.cpio.gz","linkwc-remove-fail.cpio.gz","linkw-add-fail.cpio.gz","linkw-remove-fail.cpio.gz","timesw-fail.cpio.gz","resident-fail.cpio.gz","create-fail.cpio.gz","resize-fail.cpio.gz",
                                    "nameedit-rename-fail.cpio.gz","nameedit-unlink-fail.cpio.gz","diredit-mkdir-fail.cpio.gz","diredit-rmdir-fail.cpio.gz","moveedit-fail.cpio.gz")):
        raise RuntimeError("Unexpected fault sweep completion marker")
    with log.open("xb") as f:
        if cut_marker is None:
            run(*args,stdout=f,stderr=sp.STDOUT,timeout=1800 if archive.name=="mft-count-prepare.cpio.gz" else 240)
        else:
            proc=sp.Popen(args,stdout=f,stderr=sp.STDOUT)
            deadline=time.monotonic()+240
            try:
                while proc.poll() is None and time.monotonic()<deadline:
                    if cut_marker.encode() in log.read_bytes():
                        # Only kill our disposable QEMU process. No guest sync.
                        proc.kill()
                        proc.wait(timeout=15)
                        print("Abrupt QEMU power-cut after marker:",cut_marker)
                        break
                    time.sleep(.02)
                else:
                    if not (completed_marker and proc.poll()==0 and completed_marker.encode() in log.read_bytes()):
                        print(log.read_text(errors="replace")[-8000:])
                        raise RuntimeError("Power-cut guest exited or timed out before marker")
                    print("Fault ordinal exceeded operation writes; guest verified completion.")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    output=log.read_text(errors="replace")
    print(output)
    if re.search(r"BUG:|WARNING: CPU:|Kernel panic|Oops:", output):
        raise RuntimeError("Guest kernel error")

def complex_images():
    complex_path=IMAGES/"complex.img"
    if complex_path.exists():
        regular(complex_path)
    else:
        with tempfile.TemporaryDirectory(prefix="prepare-",dir=TMP) as d:
            d=pathlib.Path(d)
            p=d/"complex.img"
            format_image(p,256*1024**2)
            qemu(initramfs("prepare",d),[p],d/"prepare.log",writable=True)
            if "FIXTURE_PREP=PASS" not in (d/"prepare.log").read_text():
                raise RuntimeError("Native fixture preparation failed")
            os.link(p,complex_path)
            p.unlink()
    sparse=IMAGES/"sparse-real.img"
    if not sparse.exists():
        with gzip.open(ROOT/"tests/fixtures/sparse-real.img.gz","rb") as f:
            data=f.read(32*1024**2+1)
        if len(data)!=32*1024**2 or hashlib.sha256(data).hexdigest()!=SPARSE_SHA:
            raise RuntimeError("Damaged synthetic sparse fixture")
        exclusive(sparse,data=data)
    if sha(sparse)!=SPARSE_SHA:
        raise RuntimeError("Unexpected sparse fixture hash")

def checks(log, mode):
    output=log.read_text(errors="replace")
    if mode=="test":
        if "RNTFS_GUEST_RESULT=PASS" not in output:
            raise RuntimeError("Guest smoke test failed")
        for name,data in PAYLOAD.items():
            effective="Привет.txt" if name=="unicode.txt" else name
            assert hashlib.sha256(data).hexdigest()+"  /mnt/"+effective in output
        return
    if "BENCH_GUEST=PASS" not in output:
        raise RuntimeError("Guest benchmark failed")
    samples=collections.defaultdict(dict)
    sums=collections.defaultdict(set)
    for l in output.splitlines():
        if l.startswith("BENCH "):
            p=dict(x.split("=",1) for x in l.split()[1:])
            slot=samples[p["workload"],p["cache"],p["driver"]]
            rep=int(p["rep"])
            assert rep not in slot
            slot[rep]=float(p["ms"])
            sums[p["workload"]].add((p["sum"],p["units"]))
    expected_workloads={"seq64MiB","random4KiB","list180x10","stat180","small180"}
    assert set(samples)=={(w,c,d) for w in expected_workloads
                          for c in ("cold","warm") for d in ("ntfs3","rustntfs")}
    assert all(set(a)=={0,1,2} for a in samples.values())
    assert set(sums)==expected_workloads and all(len(a)==1 for a in sums.values())
    hashes=collections.defaultdict(dict)
    for digest,name in re.findall(r"^([a-f0-9]{64})  /([^\n]+)$",output,re.M):
        root,rel=name.split("/",1)
        assert root not in hashes[rel]
        hashes[rel][root]=digest
    expected={"bench.bin","fragment.bin","docs/子目录/данные.txt","docs/Grüße.txt","sparse.bin"}
    assert set(hashes)==expected
    for rel,values in hashes.items():
        assert set(values)==({"sparse-rust","sparse-native"} if rel=="sparse.bin" else {"rust","native"})
        assert len(set(values.values()))==1
    for k,v in sorted(samples.items()):
        times=[v[i] for i in range(3)]
        print(*k, f"{statistics.median(times):.3f} ms", "samples", times)

def persist(log,mode):
    fd,out=tempfile.mkstemp(prefix=mode+"-",suffix=".log",dir=TMP)
    with os.fdopen(fd,"wb") as f:
        f.write(log.read_bytes())
    print("Log:",out)

def clone(src,dest):
    if dest.exists() or dest.is_symlink():
        raise RuntimeError("Refusing to overwrite an existing clone")
    run("cp","--reflink=auto","--sparse=always",regular(src),dest)
    regular(dest)
    return dest

def rw_tests():
    seed=IMAGES/"complex.img"
    sparse=IMAGES/"sparse-real.img"
    before_seed=sha(seed)
    before_sparse=sha(sparse)
    tail=IMAGES/"good.img"
    before_tail=sha(tail)
    with tempfile.TemporaryDirectory(prefix="rw-experiment-",dir=TMP) as d:
        d=pathlib.Path(d)
        rust=clone(seed,d/"rust.img")
        native=clone(seed,d/"native.img")
        sparse_clone=clone(sparse,d/"sparse.img")
        tail_clone=clone(tail,d/"tail.img")
        log=d/"rw.log"
        qemu(initramfs("rw",d),[rust,native,sparse_clone,tail_clone],log,writable=True)
        output=log.read_text()
        assert "RW_GUEST=PASS" in output
        run("python3",ROOT/"scripts/check-rw.py",seed,rust,native,sparse,sparse_clone,tail,tail_clone)
        samples=collections.defaultdict(dict)
        for line in output.splitlines():
            if line.startswith("WRITE_BENCH "):
                tok=dict(x.split("=",1) for x in line.split()[1:])
                slot=samples[tok["driver"],tok["workload"]]
                rep=int(tok["rep"])
                assert rep not in slot
                slot[rep]=float(tok["ms"])
        assert set(samples)=={(d,w) for d in ("rustntfs","ntfs3") for w in ("seq128Kx32","rand4Kx128")}
        assert all(set(v)=={0,1,2} for v in samples.values())
        for k,v in sorted(samples.items()):
            print("overwrite",*k,f"{statistics.median(v.values()):.3f} ms",v)
        persist(log,"rw")
    # Native mapping tool locates the second 4 KiB block for deterministic
    # mid-request fault injection. No assumption about fixed fixture LCN.
    mapping=run("ntfscluster","-F","/bench.bin",seed,capture_output=True,text=True).stdout
    first_run=re.search(r"^\s*0\s+(\d+)\s+(\d+)\s*$",mapping,re.M)
    assert first_run and int(first_run.group(2))>=2
    disk_off=int(first_run.group(1))*4096
    for partial in (False,True):
        kind="faultpart" if partial else "fault"
        with tempfile.TemporaryDirectory(prefix="rw-"+kind+"-",dir=TMP) as d:
            d=pathlib.Path(d)
            disk=clone(seed,d/"fault.img")
            conf=d/"blkdebug.conf"
            config='[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
            if partial:
                config+=f'sector = "{(disk_off+4096)//512}"\n'
            exclusive(conf,data=config.encode())
            log=d/"fault.log"
            qemu(initramfs(kind,d),[disk],log,writable=True,fault_config=conf)
            output=log.read_text()
            assert "FAULT_GUEST=PASS" in output and "I/O error" in output
            if partial:
                expected=bytearray(seed.read_bytes())
                expected[disk_off:disk_off+4096]=b"\xee"*4096
                assert disk.read_bytes()==expected
                print("Mid-request fault: only completed 4 KiB prefix changed.")
            else:
                assert sha(disk)==before_seed
            persist(log,kind)
    assert sha(seed)==before_seed and sha(sparse)==before_sparse and sha(tail)==before_tail
    print("Original fixtures unchanged; all supported mutations verified byte-for-byte.")

def main():
    args=argparse.ArgumentParser()
    args.add_argument("mode",choices=("test","bench","rw"))
    opt=args.parse_args()
    if os.geteuid()==0:
        raise RuntimeError("Do not run host scripts as root")
    os.chdir(ROOT)
    for p in (IMAGES,TMP):
        if p.is_symlink():
            raise RuntimeError("Refusing symlink directory")
        p.mkdir(exist_ok=True)
    simple()
    complex_images()
    run("make","-j2")
    if opt.mode=="rw":
        rw_tests()
        return
    with tempfile.TemporaryDirectory(prefix=opt.mode+"-",dir=TMP) as d:
        d=pathlib.Path(d)
        if opt.mode=="test":
            run("/usr/bin/rustc","--test","--edition=2021","-C","overflow-checks=yes",
                "parser.rs","-o",d/"parser-tests")
            run(d/"parser-tests","--test-threads=2")
            paths=[IMAGES/n for n in GOOD]
            archive=initramfs("init",d)
        else:
            paths=[]
            for n in ("complex.img","sparse-real.img"):
                for driver in ("rust","native"):
                    p=d/(driver+"-"+n)
                    run("cp","--reflink=auto","--sparse=always",regular(IMAGES/n),p)
                    paths.append(p)
            archive=initramfs("bench",d)
        pre=[sha(p) for p in paths]
        log=d/"guest.log"
        qemu(archive,paths,log)
        checks(log,opt.mode)
        assert [sha(p) for p in paths]==pre
        print("All attached read-only images unchanged.")
        # Persist only non-sensitive synthetic test results.
        persist(log,opt.mode)

if __name__=="__main__":
    main()
