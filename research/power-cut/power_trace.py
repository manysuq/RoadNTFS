# SPDX-License-Identifier: GPL-2.0-only
"""Read tightly bounded blklogwrites-v1 traces for the regular-file QEMU lab."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import selectors
import shutil
import stat
import struct
import subprocess as sp
import time

SECTOR = 512
MAGIC = 0x6A736677736872
FLUSH, FUA = 1, 2
MAX_IMAGE = 256 << 20
MAX_LOG = 512 << 20


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def private_regular(path, max_size):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
            and 0 < st.st_size <= max_size, f"not a private synthetic regular file: {path.name}")
    return st.st_size


@dataclass(frozen=True)
class Write:
    offset: int
    payload: bytes
    fua: bool = False


@dataclass(frozen=True)
class Flush:
    pass


def read_trace(path, device_size, *, allow_fua_records=False):
    """Refuse ambiguity: no discard/mark/unknown flags or short log records.

    QEMU v10.0.13 does not record FUA on normal pwrite. Keep the optional
    reader flag for explicitly audited other sources, not for QEMU capture.
    """
    cap = private_regular(path, MAX_LOG)
    require(SECTOR <= device_size <= MAX_IMAGE and not device_size % SECTOR,
            "unexpected synthetic image size")
    with path.open("rb") as f:
        sb = f.read(SECTOR)
        require(len(sb) == SECTOR, "short trace superblock")
        magic, version, count, sector = struct.unpack_from("<QQQI", sb)
        require((magic, version, sector) == (MAGIC, 1, SECTOR) and not any(sb[28:]),
                "unknown trace format")
        require(0 < count <= 2 * device_size // SECTOR and (count + 1) * SECTOR <= cap,
                "trace count outside fixture budget")
        for _ in range(count):
            raw = f.read(SECTOR)
            require(len(raw) == SECTOR, "short trace header")
            offset, length, flags, extra = struct.unpack_from("<QQQQ", raw)
            require(not extra and not any(raw[32:]), "unexpected extension in trace record")
            if flags == FLUSH:
                require(offset == length == 0, "flush with data or offset")
                yield Flush()
            else:
                require(flags == 0 or allow_fua_records and flags == FUA, "unsupported record flags")
                offset *= SECTOR
                length *= SECTOR
                require(length and offset + length <= device_size and f.tell() + length <= cap,
                        "write outside image or trace")
                payload = f.read(length)
                require(len(payload) == length, "short trace payload")
                yield Write(offset, payload, bool(flags & FUA))
        require(f.tell() == cap, "unindexed trace suffix")


def spans(sectors):
    for _, values in groupby(enumerate(sorted(sectors)), lambda entry: entry[1] - entry[0]):
        sequence = [item[1] for item in values]
        yield sequence[0] * SECTOR, (sequence[-1] + 1) * SECTOR


class Replay:
    """One bounded model: last volatile version of a sector may survive or not."""

    def __init__(self, seed, records):
        self.live = bytearray(seed)
        self.stable = bytearray(seed)
        self.dirty = set()
        self.events = []
        self.after_flush = []
        self.writes = self.flushes = 0
        for seq, record in enumerate(records, 1):
            if isinstance(record, Flush):
                self.flushes += 1
                self.events.append(dict(seq=seq, kind="flush", sectors=len(self.dirty)))
                for start, end in spans(self.dirty):
                    self.stable[start:end] = self.live[start:end]
                self.dirty.clear()
                self.after_flush.append(seq)
            else:
                self.writes += 1
                o, z = record.offset, record.payload
                end = o + len(z)
                require(0 <= o < end <= len(self.live) and not o % SECTOR and not end % SECTOR,
                        "invalid replay write")
                self.live[o:end] = z
                sectors = range(o // SECTOR, end // SECTOR)
                if record.fua:
                    self.stable[o:end] = z
                    self.dirty.difference_update(sectors)
                else:
                    self.dirty.update(sectors)
                self.events.append(dict(seq=seq, kind="write", offset=o, size=len(z), fua=record.fua,
                                        sha256=hashlib.sha256(z).hexdigest()))

    def materialize(self, path, keep=()):
        """Only create new regular files. Never apply a trace to an input disk."""
        selected = set(keep)
        require(selected <= self.dirty, "retaining sector not volatile at this cut")
        with path.open("xb") as f:
            f.write(self.stable)
            for start, end in spans(selected):
                f.seek(start)
                f.write(memoryview(self.live)[start:end])
            f.flush()
            os.fsync(f.fileno())


def qemu_base(vmlinuz, initrd):
    qargs = []
    for env, option in [("RK_SWAP_BIOS", "-bios"), ("RK_SWAP_QEMU_L", "-L")]:
        if env in os.environ:
            qargs += [option, os.environ[env]]
    return [
        "qemu-system-x86_64", "-machine", "pc,accel=tcg", "-cpu", "max", "-smp", "2",
        "-m", "512", "-nodefaults", "-display", "none", "-serial", "stdio", "-monitor",
        "none", "-nic", "none", "-no-reboot", *qargs, "-kernel", vmlinuz, "-initrd", initrd,
        "-append", "console=ttyS0 rdinit=/init panic=3 loglevel=7",
    ]


def capture(vmlinuz, initrd, private_dir, seed_path, marker):
    """Run one quiescent cut. Caller supplies a *freshly generated* regular seed.

    The guest must validate cache semantics before the selected marker and pause
    without outstanding mutations there. This is not an arbitrary timing cut.
    """
    require(os.geteuid() != 0, "lab must never run as root")
    attrs = private_dir.lstat()
    require(stat.S_ISDIR(attrs.st_mode) and not attrs.st_mode & 0o077
            and attrs.st_uid == os.getuid(), "capture requires a private case directory")
    size = private_regular(seed_path, MAX_IMAGE)
    drive, trace = private_dir / "device.img", private_dir / "qemu.wlog"
    with drive.open("xb") as target, seed_path.open("rb") as source:
        shutil.copyfileobj(source, target)
    trace.touch(exist_ok=False)
    graph = {
        "driver": "blklogwrites", "node-name": "rntfs-cut", "log-sector-size": SECTOR,
        "log-super-update-interval": 1,
        "file": {"driver": "file", "filename": str(drive), "cache": {"no-flush": False}},
        "log": {"driver": "file", "filename": str(trace), "cache": {"no-flush": False}},
    }
    cmd = [
        *qemu_base(vmlinuz, initrd), "-blockdev", json.dumps(graph),
        "-device", ("virtio-blk-pci,drive=rntfs-cut,write-cache=on,"
                    "logical_block_size=512,physical_block_size=4096"),
    ]
    p = sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.STDOUT)
    serial = bytearray()
    end = time.monotonic() + 180
    seen = False
    try:
        with selectors.DefaultSelector() as select:
            select.register(p.stdout, selectors.EVENT_READ)
            while time.monotonic() < end:
                ready = select.select(timeout=min(1, max(0, end - time.monotonic())))
                if not ready:
                    if p.poll() is not None:
                        break
                    continue
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    break
                serial.extend(chunk)
                require(len(serial) < 8 << 20, "guest serial budget exceeded")
                if marker.encode() + b"\r\n" in serial or marker.encode() + b"\n" in serial:
                    seen = True
                    break
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=15)
        p.stdout.close()
    (private_dir / "guest-serial.log").write_bytes(serial)
    text = serial.decode(errors="replace")
    require(seen and p.returncode == -9 and "POWER_DEVICE=write-back/no-fua" in text
            and "=FAIL" not in text and "BUG:" not in text,
            f"missing valid cache/cut evidence: {text[-1200:]}")
    replay = Replay(seed_path.read_bytes(), read_trace(trace, size))
    # Cross-check the purported full recorded data against the actual QEMU
    # guest image. A truncated, missing, or incorrectly decoded write cannot
    # pass on changed sectors. This is NOT a post-power-loss image.
    require(drive.read_bytes() == replay.live, "logged live replay differs from raw QEMU witness")
    (private_dir / "events.json").write_text(json.dumps({
        "serial_marker": marker, "device": "write-back/no-fua",
        "super_update_interval": 1, "volatile_sectors": len(replay.dirty),
        "events": replay.events,
    }, indent=2))
    return replay, text
