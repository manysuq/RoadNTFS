#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Power-loss snapshots from typed ledger guest phases on private synthetic images.

All generation, guest module binding, replay, and exact-byte checks use the
typed qualified test's own independently generated fixture. The block trace
reconstruction adds no changes to the tested ledger implementation.
"""
import argparse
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
sys.path.insert(0, str(HERE.parent / "ownership-typed"))
import ledger_gate as t

g = t.base
PHASES = {3: "GUARD and complete DATA, before ACTIVE",
          4: "ACTIVE committed, before HOME",
          5: "first HOME write completed, before fence",
          9: "CLEAN_NEW durable, before native dirty clear",
          10: "primary dirty clear completed, before mirror/fence",
          6: "confirmed VFS fsync"}


def build_guest(tmp):
    source = (g.HERE / "guest_swap_init.c").read_text()
    anchor = '  check(!mount("proc","/proc","proc",0,NULL),"guest proc mount");'
    require(source.count(anchor) == 1, "guest source anchor changed")
    source = source.replace(anchor, anchor + '''
  check(!mkdir("/sys",0755)||errno==EEXIST,"create sys");
  check(!mount("sysfs","/sys","sysfs",0,NULL),"guest sysfs");
  if(mode==0) {
    char v[32]={0};int d=open("/sys/block/vda/queue/write_cache",O_RDONLY);
    check(d>=0&&read(d,v,sizeof(v)-1)>0&&!strcmp(v,"write back\\n"),"cache mode");
    close(d);memset(v,0,sizeof(v));d=open("/sys/block/vda/queue/fua",O_RDONLY);
    check(d>=0&&read(d,v,sizeof(v)-1)>0&&!strcmp(v,"0\\n"),"unexpected FUA");
    close(d);puts("POWER_DEVICE=write-back/no-fua");
  }
''')
    pid1c, pid1 = tmp / "pid1.c", tmp / "pid1"
    pid1c.write_text(source)
    sp.run(["cc", "-static", "-pthread", "-O2", "-Wall", "-Wextra", "-Werror",
            pid1c, "-o", pid1], check=True)
    return pid1.read_bytes()


def assert_protocol_views(replay, fixture, phase, values):
    f = fixture
    stable, live, b = replay.stable, replay.live, t.B
    def block(image, at):
        return image[at:at+b]
    # The published pair and its independent descriptor remain byte-exact.
    ctl = f["ranges"][2]
    desc = t.desc(f, 1, 1, 0, values[1])
    h = t.crc(desc)
    marker = lambda state, seq: t.marker(f["cookie"], state, seq, 1, 0, h)
    m1 = marker(t.GUARD, 1)
    m2 = marker(t.ACTIVE, 2)
    m3 = marker(t.CLEAN_NEW, 3)
    expect_r0 = m2 if phase != 3 else t.marker(f["cookie"], t.INIT, 0, 0, 0, 0)
    expect_r1 = m3 if phase in (9, 10, 6) else m1
    require(stable[ctl:ctl+2*b] == expect_r0*2 and stable[ctl+2*b:ctl+4*b] == expect_r1*2,
            "wrong durable decision at typed phase")
    require(stable[ctl+(4+t.DP)*b:ctl+(4+2*t.DP)*b] == desc, "full descriptor not durable")
    require(stable[f["ranges"][1]:f["ranges"][1]+t.N] == values[1], "completed DATA fence did not persist")
    for pos, old, new in zip(f["plans"], f["groups"][0], f["groups"][1]):
        require(block(stable, pos) == (new if phase in (9, 10, 6) else old),
                "stable HOME MFT group differs from expected generation")
    for i, pos in enumerate((f["guard"], f["mirror"])):
        require(block(stable, pos) == (f["clean"][i] if phase == 6 else f["dirty"][i]),
                "stable native dirty evidence changed early")
    pending = {5: f["plans"][0], 10: f["guard"]}.get(phase)
    expect_dirty = (set(range(pending//SECTOR, (pending+b)//SECTOR))
                    if pending is not None else set())
    require(replay.dirty == expect_dirty, "volatile HOME/guard tail isn't the expected actual write")
    if phase == 5:
        require(block(live, pending) == f["groups"][1][0], "no completed first HOME write")
    elif phase == 10:
        require(block(live, pending) == f["clean"][0], "no completed first native dirty clear")
    # Guard-open, descriptor, GUARD, dirty, DATA all require a flush; also
    # ACTIVE, HOME, CLEAN, then guard-clear as execution progresses.
    floor = {3:4, 4:5, 5:5, 9:7, 10:7, 6:8}[phase]
    require(replay.flushes >= floor and replay.writes > 0, "missing typed guest flush evidence")
    return pending


def gate(layout, phases, kernel, results):
    values = [random.Random(seed).randbytes(t.N) for seed in (3102, 8673, 404)]
    with tempfile.TemporaryDirectory(prefix="rntfs-power-typed-") as name:
        tmp = Path(name)
        f = t.generate(tmp, layout == "split", values, random.Random(91).randbytes(t.N))
        seed = f["image"].read_bytes()
        bitmap = t.nt.cli("ntfscat", str(f["image"]), "/$Bitmap")
        t.instrument(tmp/"src", f)
        ko, init = g.build(tmp/"src", kernel), build_guest(tmp)
        recover = [g.mkinit(tmp, values, ko, init, 1, 0, e) for e in (0, 1)]
        for phase in phases:
            case = tmp / f"cut-{phase}"
            case.mkdir(mode=0o700)
            rd = g.mkinit(case, values, ko, init, 0, phase, 0)
            replay, serial = capture(kernel/"vmlinuz", rd, case, f["image"], f"OWNERSHIP_CUT={phase}")
            require(("SWAP_GUEST_ACK=1" in serial) == (phase == 6), "wrong VFS fsync ACK cut phase")
            pending = assert_protocol_views(replay, f, phase, values)
            ordered = sorted(replay.dirty)
            outcomes = {"drop-all": ()}
            if pending is not None:
                # The actual changed sectors determine whether a retained
                # image is truly mixed; parity alone may select equal bytes.
                changed = [
                    n for n in ordered
                    if replay.live[n*SECTOR:(n+1)*SECTOR] != replay.stable[n*SECTOR:(n+1)*SECTOR]
                ]
                require(changed, "expected volatile changed sector")
                outcomes.update({"even-sectors": ordered[::2], "odd-sectors": ordered[1::2],
                                 "all-survive": ordered})
                if len(changed) > 1:
                    outcomes["torn-changed-sectors"] = changed[::2]
            report = dict(layout=layout, phase=phase, description=PHASES[phase], ack=phase == 6,
                          writes=replay.writes, flushes=replay.flushes,
                          volatile_sectors=len(ordered), cases={})
            for label, keep in outcomes.items():
                dest = case / f"{label}.img"
                replay.materialize(dest, keep)
                # All these cuts have a stable decision. Receipt of an early
                # dirty-clear must never clear the stable ACTIVE/HOME proof.
                epoch = int(phase != 3)
                if phase == 4 and label == "drop-all":
                    probe = case / "native-dirty"
                    sp.run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
                            t.HERE/"typed_native_dirty.c", "-o", probe], check=True)
                    probe_rd = t.native_init(case, kernel, probe.read_bytes())
                    before = hashlib.sha256(dest.read_bytes()).digest()
                    text = g.runvm(kernel, dest, probe_rd)
                    require("TYPED_NATIVE_RW_REFUSED errno=" in text and "volume is dirty" in text
                            and hashlib.sha256(dest.read_bytes()).digest() == before,
                            "stock ordinary RW mount failed to refuse dirty power-cut image")
                    report["stock_probe"] = "native ntfs3 RW refused durable dirty ACTIVE; image unchanged"
                g.runvm(kernel, dest, recover[epoch])
                t.exact(dest, seed, f, epoch, values, bitmap)
                report["cases"][label] = dict(retained=len(keep), recovered_epoch=epoch)
                if phase == 6 and label == "drop-all":
                    native = case / "native"
                    sp.run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
                            g.HERE/"guest_native_init.c", "-o", native], check=True)
                    rd = t.native_init(case, kernel, native.read_bytes(), [values[1], values[0]])
                    before = hashlib.sha256(dest.read_bytes()).digest()
                    g.runvm(kernel, dest, rd, readonly=True)
                    require(hashlib.sha256(dest.read_bytes()).digest() == before,
                            "native read-only changed recovered image")
                    report["stock_probe"] = "native ntfs3 RO exact target/reserve and image unchanged"
                dest.unlink()
            require(f["image"].read_bytes() == seed, "seed changed")
            print("TYPED_POWER_CUT_PASS " + json.dumps(report, sort_keys=True), flush=True)
            results.append(report)
            (case / "device.img").unlink()
            (case / "qemu.wlog").unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=["shared", "split", "both"], default="split")
    parser.add_argument("--phase", action="append", type=int, choices=PHASES)
    parser.add_argument("--report", type=Path)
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
