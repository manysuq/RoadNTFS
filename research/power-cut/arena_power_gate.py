#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Capture flush-sensitive WAL v2 cuts on a verified synthetic 512e QEMU seed."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile

from power_trace import SECTOR, capture, private_regular, qemu_base, require

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
sys.path.insert(0, str(SRC / "scripts"))
import run as vm

B = 4096
PHASE = {1:"completed WAL payload before fence", 2:"completed ACTIVE copies before fence",
         3:"completed HOME before fence", 6:"confirmed VFS fsync with old HOME"}


def sub(s, a, b):
    require(s.count(a) == 1, f"source anchor drift: {a!r}")
    return s.replace(a, b)


def patch(root, file, a, b):
    p = root/file
    p.write_text(sub(p.read_text(), a, b))


def build(root, kernel):
    root.mkdir(mode=0o700)
    for p in SRC.iterdir():
        if p.suffix in (".rs", ".c") or p.name == "Makefile":
            shutil.copyfile(p, root/p.name)
    (root/"guest").mkdir()
    patch(root, "vfs.c", "static bool arena_trace;", """
#include <linux/delay.h>
static unsigned int arena_power_phase;
module_param(arena_power_phase,uint,0400);
void rntfs_arena_power_pause(u32 phase);
void rntfs_arena_power_pause(u32 phase) {
    if (arena_power_phase != phase)
        return;
    pr_notice("ARENA_POWER_CUT=%u\\n", phase);
    for (;;) msleep(1000);
}
static bool arena_trace;""")
    patch(root, "journal.rs", "pub(crate) trait Io {", """
pub(crate) trait Io {
    fn arena_power_pause(&mut self, _: u32) {}""")
    patch(root, "parser.rs", "impl journal::Io for KernelJournalIo {", """
impl journal::Io for KernelJournalIo {
    fn arena_power_pause(&mut self, phase:u32) {
        unsafe extern "C" { fn rntfs_arena_power_pause(phase:u32); }
        unsafe { rntfs_arena_power_pause(phase); }
    }""")
    patch(root, "arena_redo.rs", "io.write(self.control_block(slot,r)?,bytes)?;}\n        io.flush()",
          "io.write(self.control_block(slot,r)?,bytes)?;}\n"
          "        if bytes.get(64..72)==Some(&3u64.to_le_bytes()) {io.arena_power_pause(2);}\n        io.flush()")
    patch(root, "arena_redo.rs", "io.arena_data_extent(self.desc.data(0)?,data,true)?;\n        io.flush()?;",
          "io.arena_data_extent(self.desc.data(0)?,data,true)?;\n"
          "        io.arena_power_pause(1);\n        io.flush()?;")
    patch(root, "arena_redo.rs", "for r in self.pending()? {io.write_blocks(r.plan()?,r.cache(cache)?)?;}\n        }\n        io.flush()?;",
          "for r in self.pending()? {io.write_blocks(r.plan()?,r.cache(cache)?)?;}\n        }\n"
          "        io.arena_power_pause(3);\n        io.flush()?;")
    p = sp.run(["make", "-C", kernel/"build", "M="+str(root),
                "RUSTC="+os.environ["RK_SWAP_RUSTC"], "PAHOLE="+os.environ["RK_SWAP_PAHOLE"],
                "-j2", "modules"], stdout=sp.PIPE, stderr=sp.STDOUT)
    print(p.stdout.decode(errors="replace")[-3500:], flush=True)
    p.check_returncode()


def ramdisk(root, case, mode, phase=0):
    s = (SRC/"guest/arena_cloud_gate.c").read_text()
    s = sub(s, ' S(ARENA_MIRROR_VALUE) :"",0);',
            f' S(ARENA_MIRROR_VALUE) " arena_power_phase={phase}" :"",0);')
    if mode in ("cut", "clean"):
        s = sub(s, ' check(!fsync(fd),"fsync");uint64_t c=ns();',
                ' check(!fsync(fd),"fsync");uint64_t c=ns();puts("POWER_FSYNC_RETURNED=1");')
        s = sub(s, ',"proc");', ''' ,"proc");
 int a_sys=mkdir("/sys",0755);check(!a_sys||errno==EEXIST,"sys dir");
 check(!mount("sysfs","/sys","sysfs",0,NULL),"sysfs");
 char b_cache[32]={0};int sfd=open("/sys/block/vda/queue/write_cache",O_RDONLY);
 check(sfd>=0&&read(sfd,b_cache,sizeof(b_cache)-1)>0&&!strcmp(b_cache,"write back\\n"),"cache");
 close(sfd);memset(b_cache,0,sizeof(b_cache));sfd=open("/sys/block/vda/queue/fua",O_RDONLY);
 check(sfd>=0&&read(sfd,b_cache,sizeof(b_cache)-1)>0&&!strcmp(b_cache,"0\\n"),"fua");
 close(sfd);puts("POWER_DEVICE=write-back/no-fua");''')
    if mode == "native-ro":
        s = sub(s, '#if defined(ARENA_NATIVE)\n module("/ntfs3.ko");',
                '#if defined(ARENA_NATIVE)\n module("/ntfs3.ko");'
                'check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock RO");'
                'verify();check(!umount("/mnt"),"stock RO unmount");puts("NATIVE_POWER_READ_ONLY=PASS");end(1);')
        mode = "native"
    (root/"guest/arena_cloud_gate.c").write_text(s)
    return vm.initramfs("arena-cloud-"+mode, case)


def selector(buf, at, generation, members):
    page = buf[at:at+B]
    return (len(page) == B and page[:8] == b"RNTFAS01"
            and struct.unpack_from("<I", page, 8)[0] == 2
            and struct.unpack_from("<QI", page, 64) == (generation, members))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path, help="already generated arena-stream-seed volume.img")
    parser.add_argument("--phase", action="append", type=int, choices=PHASE)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    require(os.geteuid() != 0 and __debug__, "lab requires non-root and Python assertions")
    os.environ.update(RNTFS_ARENA_MIRROR="1", RNTFS_ARENA_OWNED="1", RNTFS_ARENA_VARIANT="sliced")
    spec = importlib.util.spec_from_file_location("arena_power_probe", SRC/"scripts/arena-cloud-probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    src = args.seed.absolute()
    identity = src.parent/"identity.json"
    n = private_regular(src, 128 << 20)
    private_regular(identity, 8192)
    require(n == (128 << 20) and src.name == "volume.img"
            and src.parent.name.startswith("arena-native-seed-"), "verified synthetic fixture required")
    info = json.loads(identity.read_text())
    seed = src.read_bytes()
    require(hashlib.sha256(seed).hexdigest() == info["seed_sha"], "seed SHA changed")
    base = info["anchor_base"]
    require(info["anchor_bytes"] == 4118*B and not any(seed[base:base+4118*B])
            and probe.seedmod.m2.mapping(src, probe.seedmod.m2.JNAME) == [(0, base, 4118*B)], "v2 anchor")
    want = probe.expected()
    runs = probe.seedmod.m2.mapping(src, "stream.bin")
    require(len(runs) == 1 and runs[0][0] == 0 and runs[0][2] == len(want), "target run geometry")
    home = runs[0][1]
    require(hashlib.sha256(seed[home:home+len(want)]).hexdigest() == info["stream_logical_sha"], "target seed")
    bitmap = vm.run("ntfscat", src, "/$Bitmap", capture_output=True).stdout
    kernel = Path(os.environ["RK_SWAP_MODULES"]).resolve()
    results = []
    with tempfile.TemporaryDirectory(prefix="rntfs-arena-v2-power-") as name:
        root = Path(name)/"private"
        build(root, kernel)
        vm.ROOT = root
        for phase in args.phase or PHASE:
            case = root/f"phase-{phase}"
            case.mkdir(mode=0o700)
            rd = ramdisk(root, case, "clean" if phase == 3 else "cut", 0 if phase == 6 else phase)
            marker = "ARENA_FSYNC_ACK_CUT" if phase == 6 else f"ARENA_POWER_CUT={phase}"
            replay, serial = capture(kernel/"vmlinuz", rd, case, src, marker)
            require(("POWER_FSYNC_RETURNED=1" in serial) == (phase in (3, 6)), "incorrect VFS ACK status")
            active = (base, base+4116*B)
            data = base+20*B
            stable, live = replay.stable, replay.live
            if phase == 1:
                require(live[data:data+len(want)] == want, "guest did not finish WAL DATA")
            else:
                probe.wire(live, src, info, home, want)
            if phase in (3, 6):
                probe.wire(stable, src, info, home, want)
            else:
                require(all(selector(stable, at+B, 2, 0) and not selector(stable, at, 3, 128)
                            for at in active), "unexpected stable selector")
            require(stable[home:home+len(want)] == seed[home:home+len(want)], "HOME stable too early")
            require(live[home:home+len(want)] == (want if phase == 3 else seed[home:home+len(want)]),
                    "HOME live at wrong stage")
            expect_dirty = {1:range(base+2*B,data+len(want),SECTOR),
                            2:[x for at in active for x in range(at,at+B,SECTOR)],
                            3:range(home,home+len(want),SECTOR),6:[]}[phase]
            require(replay.dirty == {x//SECTOR for x in expect_dirty},
                    f"volatile count/addresses wrong at phase {phase}: {len(replay.dirty)}")
            require(replay.flushes >= {1:2,2:3,3:4,6:4}[phase], "missing durable flush barriers")
            ordered = sorted(replay.dirty)
            outcomes = {"drop-all": ()}
            if ordered:
                outcomes.update({"even-sectors":ordered[::2],"odd-sectors":ordered[1::2],
                                 "keep-all":ordered})
            if phase == 2:
                outcomes["one-active-replica"] = ordered[:B//SECTOR]
            report = dict(phase=phase,description=PHASE[phase],writes=replay.writes,
                          flushes=replay.flushes,volatile_sectors=len(ordered),cases={},ack=phase in (3,6))
            for label, selection in outcomes.items():
                recovery = case/label
                recovery.mkdir(mode=0o700)
                dest = recovery/"volume.img"
                replay.materialize(dest, selection)
                is_new = phase in (3,6) or phase == 2 and label in ("one-active-replica","keep-all")
                with dest.open("rb") as f:
                    actual = []
                    for at in active:
                        f.seek(at)
                        actual.append(f.read(B) == live[at:at+B] and selector(live,at,3,128))
                require(any(actual) == is_new, "unexpected effective ACTIVE evidence")
                rd = ramdisk(root,recovery,"recover" if is_new else "old")
                vm.qemu(rd,[dest],recovery/"recovery.log",writable=True)
                require("ARENA_CLOUD_GUEST=PASS" in (recovery/"recovery.log").read_text(errors="replace"),
                        "cold replay guest did not pass")
                raw, exp = dest.read_bytes(), bytearray(seed)
                exp[base:base+4118*B] = raw[base:base+4118*B]
                if is_new:
                    exp[home:home+len(want)] = want
                    probe.wire(raw,src,info,home,want,drained=True)
                require(raw == exp, "changed unrelated DATA/MFT/bitmap/slack")
                require(vm.run("ntfscat",dest,"/stream.bin",capture_output=True).stdout ==
                        exp[home:home+len(want)],"independent native logical data mismatch")
                require(vm.run("ntfscat",dest,"/$Bitmap",capture_output=True).stdout == bitmap,
                        "volume bitmap changed")
                report["cases"][label] = dict(retained=len(selection),recovered_epoch=int(is_new))
                if phase == 6:
                    stock = recovery/"stock"
                    stock.mkdir()
                    rd = ramdisk(root,stock,"native-ro")
                    before = vm.sha(dest)
                    command = [*qemu_base(kernel/"vmlinuz",rd),"-drive",
                               f"if=none,id=n,file={dest},readonly=on,format=raw,cache=none",
                               "-device","virtio-blk-pci,drive=n"]
                    out = sp.run(command,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=180,check=True).stdout
                    require(b"NATIVE_POWER_READ_ONLY=PASS" in out and vm.sha(dest) == before,
                            f"independent stock read refused or mutated: {out[-1400:]!r}")
                    report["stock_probe"] = "stock ntfs3 RO 16MiB exact; recovered image unchanged"
                dest.unlink()
            require(src.read_bytes() == seed, "read-only seed modified")
            print("ARENA_POWER_CUT_PASS "+json.dumps(report,sort_keys=True),flush=True)
            results.append(report)
            (case/"device.img").unlink()
            (case/"qemu.wlog").unlink()
    if args.report:
        with args.report.open("x") as f:
            json.dump(results,f,indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
