#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual block-log power-cut qualification for the bounded ownership branch.

Use the existing synthetic fixture, VFS init and cold replay/byte oracles.
Patch only the disposable source copy: three added pauses before fences and
a guest observed device cache assertion. No arbitrary image or root arguments.
"""
import argparse
import binascii
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess as sp
import sys
import tempfile

from power_trace import SECTOR, capture, require

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ownership-swap"))
import guest_swap_gate as g

PHASES = {8: "unflushed DATA", 9: "unflushed ACTIVE replicas", 3: "unflushed first HOME",
          11: "unflushed CLEAN replicas", 6: "confirmed VFS fsync"}


def replace_once(s, before, after):
    require(s.count(before) == 1, f"source drift before {before!r}")
    return s.replace(before, after)


def build_guest(tmp, kernel, header):
    source = tmp / "src"
    g.instrument(source, header)
    owned = source / "guest_swap_kernel.h"
    text = owned.read_text()
    text = replace_once(text,
                        "    rc=swap_fence(sb);if(rc)goto out;\n    swap_pause(1);",
                        "    swap_pause(8);\n    rc=swap_fence(sb);if(rc)goto out;\n    swap_pause(1);")
    text = replace_once(text,
                        "    rc=rntfs_write_disk_raw(sb,p+SWAP_BLOCK,b,SWAP_BLOCK);if(rc)return rc;\n    return swap_fence(sb);",
                        "    rc=rntfs_write_disk_raw(sb,p+SWAP_BLOCK,b,SWAP_BLOCK);if(rc)return rc;\n"
                        "    if(g)swap_pause(g%2?9:11);\n    return swap_fence(sb);")
    owned.write_text(text)
    ko = g.build(source, kernel)

    init = (g.HERE / "guest_swap_init.c").read_text()
    init = replace_once(init, "int main(void) {", """static void device_cache(const char *path, const char *want) {
  char b[64]={0};int fd=open(path,O_RDONLY);
  check(fd>=0&&read(fd,b,sizeof(b)-1)>0&&!strcmp(b,want),path);
  close(fd);
}
int main(void) {""")
    init = replace_once(init, '  check(!mount("proc","/proc","proc",0,NULL),"guest proc mount");',
                        '''  check(!mount("proc","/proc","proc",0,NULL),"guest proc mount");
  check(!mkdir("/sys",0755)||errno==EEXIST,"create sys");
  check(!mount("sysfs","/sys","sysfs",0,NULL),"guest sysfs");
  if(mode==0) {
    device_cache("/sys/block/vda/queue/write_cache","write back\\n");
    device_cache("/sys/block/vda/queue/fua","0\\n");
    puts("POWER_DEVICE=write-back/no-fua");
  }''')
    pid1, pid1c = tmp / "pid1", tmp / "pid1.c"
    pid1c.write_text(init)
    sp.run(["cc", "-static", "-pthread", "-O2", "-Wall", "-Wextra", "-Werror",
            pid1c, "-o", pid1], check=True)
    return ko, pid1.read_bytes()


def stock_probe(tmp, kernel, img, value, reserve):
    native = tmp / "native"
    sp.run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
            g.HERE / "guest_native_init.c", "-o", native], check=True)

    def mod(name):
        return sp.run(["zstd", "-dc", kernel / "kernel" / name], stdout=sp.PIPE, check=True).stdout

    rd = tmp / "native.cpio.gz"
    rd.write_bytes(g.newc([
        ("dev", 0o40755, b"", 0, 0), ("dev/console", 0o20600, b"", 5, 1),
        ("mnt", 0o40755, b"", 0, 0), ("init", 0o100755, native.read_bytes(), 0, 0),
        ("ntfs3.ko", 0o100400, mod("fs/ntfs3/ntfs3.ko.zst"), 0, 0),
        ("nls_utf8.ko", 0o100400, mod("fs/nls/nls_utf8.ko.zst"), 0, 0),
        ("target-expected", 0o100400, value, 0, 0),
        ("scratch-expected", 0o100400, reserve, 0, 0),
    ]))
    before = hashlib.sha256(img.read_bytes()).digest()
    g.runvm(kernel, img, rd, readonly=True)
    require(hashlib.sha256(img.read_bytes()).digest() == before, "native RO changed recovered image")
    return "native ntfs3 RO exact target and reserve; image unchanged"


def verify_prereplay(replay, phase, values, reserved, groups, base, ranges, cookie, raw_seed):
    """Refuse a vacuous gate or hidden durability mismatches at the cut."""
    stable, live = replay.stable, replay.live
    a = g.cert(cookie, 1, binascii.crc32(values[1]) & 0xFFFFFFFF)
    c = g.cert(cookie, 2)
    ctl = ranges[2]
    want_flush = {8: 1, 9: 2, 3: 3, 11: 4, 6: 5}
    # Linux may optimize a final empty flush; an additional empty flush is
    # allowed, but never let it turn a test of volatile tail into a clean cut.
    require(replay.flushes >= want_flush[phase] and replay.writes > 0, "missing barrier/actual writes")
    owners = {(ranges[1] + x)//SECTOR for x in range(0, g.N, SECTOR)}
    active = {(ctl + x)//SECTOR for x in range(2*g.B, 4*g.B, SECTOR)}
    clean = {(ctl + x)//SECTOR for x in range(0, 2*g.B, SECTOR)}
    home = {(base[0] + x)//SECTOR for x in range(0, g.B, SECTOR)}
    want_dirty = {8: owners, 9: active, 3: home, 11: clean, 6: set()}
    require(replay.dirty == want_dirty[phase],
            f"unexpected volatile sector set at phase {phase}: {len(replay.dirty)} vs {len(want_dirty[phase])}")
    require(live[ranges[1]:ranges[1]+g.N] == values[1], "the actual guest DATA never completed")
    require(stable[ranges[1]:ranges[1]+g.N] == (reserved if phase == 8 else values[1]),
            "stable DATA at wrong phase")
    require(stable[ctl+2*g.B:ctl+4*g.B] == (a*2 if phase in (3, 11, 6) else bytes(2*g.B)),
            "stable ACTIVE publication at wrong phase")
    require(stable[ctl:ctl+2*g.B] == (c*2 if phase == 6 else raw_seed[ctl:ctl+2*g.B]),
            "stable CLEAN publication at wrong phase")
    if phase == 9:
        require(live[ctl+2*g.B:ctl+4*g.B] == a*2, "completed ACTIVE missing")
    if phase == 11:
        require(live[ctl:ctl+2*g.B] == c*2, "completed CLEAN missing")
    for pos, old, new in zip(base, groups[0], groups[1]):
        require(stable[pos:pos+g.B] == (new if phase in (11, 6) else old), "wrong stable MFT HOME")
    return a


def gate(layout, phases, kernel, out):
    values = [random.Random(seed).randbytes(g.N) for seed in (3102, 8673, 404)]
    reserved = random.Random(91).randbytes(g.N)
    with tempfile.TemporaryDirectory(prefix="rntfs-power-ownership-") as name:
        tmp = Path(name)
        seed, header, groups, base, ranges, cookie = g.generate(tmp, layout == "split", values, reserved)
        raw_seed = seed.read_bytes()
        bitmap = g.nt.cli("ntfscat", str(seed), "/$Bitmap")
        ko, init = build_guest(tmp, kernel, header)
        recover = [g.mkinit(tmp, values, ko, init, 1, 0, e) for e in (0, 1)]
        for phase in phases:
            case = tmp / f"cut-{phase}"
            case.mkdir(mode=0o700)
            rd = g.mkinit(case, values, ko, init, 0, phase, 0)
            replay, serial = capture(kernel / "vmlinuz", rd, case, seed, f"OWNERSHIP_CUT={phase}")
            require(("SWAP_GUEST_ACK=1" in serial) == (phase == 6), "wrong VFS ACK boundary")
            a = verify_prereplay(replay, phase, values, reserved, groups, base, ranges, cookie, raw_seed)
            # Retain exact sectors, not arbitrary bit damage. Include a truly
            # torn MFT write and an unacknowledged one-replica ACTIVE commit.
            ordered = sorted(replay.dirty)
            outcomes = {"drop-all": ()}
            if ordered:
                outcomes.update({"even-sectors": ordered[::2], "odd-sectors": ordered[1::2],
                                 "all-survive": ordered})
            if phase == 9:
                outcomes["one-active-replica"] = ordered[:g.B//SECTOR]
            report = dict(layout=layout, phase=phase, description=PHASES[phase],
                          writes=replay.writes, flushes=replay.flushes,
                          volatile_sectors=len(ordered), cases={}, ack=phase == 6)
            for tag, keep in outcomes.items():
                dest = case / f"{tag}.img"
                replay.materialize(dest, keep)
                # Independent decision uses exact checksum-bearing on-disk
                # marker bytes, not test driver's selected action or return.
                with dest.open("rb") as f:
                    f.seek(ranges[2] + 2*g.B)
                    selected = a in [f.read(g.B), f.read(g.B)]
                epoch = int(selected)
                require(epoch == (1 if phase in (3, 11, 6) or
                                   phase == 9 and tag in ("one-active-replica", "all-survive")
                                   else 0), "unexpected materialized selector decision")
                g.runvm(kernel, dest, recover[epoch])
                g.exact_raw(dest, raw_seed, groups, base, ranges, epoch, values, bitmap)
                report["cases"][tag] = dict(retained=len(keep), recovered_epoch=epoch)
                if phase == 6 and tag == "drop-all":
                    report["stock_probe"] = stock_probe(case, kernel, dest, values[1], values[0])
                dest.unlink()
            require(seed.read_bytes() == raw_seed, "seed modified")
            print("POWER_CUT_PASS " + json.dumps(report, sort_keys=True), flush=True)
            out.append(report)
            (case / "device.img").unlink()
            (case / "qemu.wlog").unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=["shared", "split", "both"], default="split")
    parser.add_argument("--phase", choices=PHASES, type=int, action="append")
    parser.add_argument("--report", type=Path, help="write new JSON report to specified path")
    args = parser.parse_args()
    require(os.geteuid() != 0, "never run this QEMU exercise as root")
    kernel = Path(os.environ["RK_SWAP_MODULES"]).resolve()
    results = []
    for layout in ("shared", "split") if args.layout == "both" else (args.layout,):
        gate(layout, args.phase or list(PHASES), kernel, results)
    if args.report:
        with args.report.open("x") as f:
            json.dump(results, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
