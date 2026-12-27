# SPDX-License-Identifier: GPL-2.0-only
import io
import os
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile
import unittest

from power_trace import FLUSH, FUA, MAGIC, SECTOR, Flush, Replay, Write, capture, read_trace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/ownership-swap"))
from guest_native_read import newc


def encode(records):
    buf = io.BytesIO()
    buf.write(struct.pack("<QQQI", MAGIC, 1, len(records), SECTOR).ljust(SECTOR, b"\0"))
    for rec in records:
        if isinstance(rec, Flush):
            o, z, flags = 0, b"", FLUSH
        else:
            o, z, flags = rec.offset // SECTOR, rec.payload, FUA if rec.fua else 0
        buf.write(struct.pack("<QQQQ", o, len(z) // SECTOR, flags, 0).ljust(SECTOR, b"\0"))
        buf.write(z)
    return buf.getvalue()


class ModelTest(unittest.TestCase):
    def test_strict_trace_and_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trace"
            records = [Write(0, b"X" * SECTOR), Write(SECTOR, b"B" * SECTOR, True),
                       Flush(), Write(SECTOR, b"C" * SECTOR)]
            p.write_bytes(encode(records))
            with self.assertRaises(RuntimeError):
                list(read_trace(p, SECTOR * 8))
            trace = list(read_trace(p, SECTOR * 8, allow_fua_records=True))
            self.assertEqual(trace, records)
            replay = Replay(bytes(SECTOR * 8), trace)
            self.assertEqual(replay.dirty, {1})
            self.assertEqual(replay.stable[:2 * SECTOR], b"X" * SECTOR + b"B" * SECTOR)
            out = Path(d) / "new"
            replay.materialize(out, {1})
            self.assertEqual(out.read_bytes(), replay.live)
            with self.assertRaises(FileExistsError):
                replay.materialize(out)
            p.write_bytes(encode(records)[:-SECTOR])
            with self.assertRaises(RuntimeError):
                list(read_trace(p, SECTOR * 8, allow_fua_records=True))
            p.write_bytes(encode(records) + bytes(SECTOR))
            with self.assertRaises(RuntimeError):
                list(read_trace(p, SECTOR * 8, allow_fua_records=True))

    def test_fua_only_its_range(self):
        replay = Replay(bytes(8 * SECTOR),
                        [Write(0, b"A" * (2 * SECTOR)), Write(SECTOR, b"B" * SECTOR, True),
                         Write(SECTOR, b"C" * SECTOR)])
        self.assertEqual(replay.dirty, {0, 1})
        self.assertEqual(replay.stable[:2 * SECTOR], bytes(SECTOR) + b"B" * SECTOR)
        self.assertEqual(replay.live[:2 * SECTOR], b"A" * SECTOR + b"C" * SECTOR)

    @unittest.skipUnless(os.environ.get("RNTFS_POWER_VM_CONTROL") == "1", "enable actual QEMU control")
    def test_guest_positive_and_negative_controls(self):
        k = Path(os.environ["RNTFS_KERNEL_IMAGE"])
        with tempfile.TemporaryDirectory(prefix="rntfs-power-control-") as d:
            d = Path(d)
            exe = d / "guest"
            sp.run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
                    Path(__file__).with_name("guest_control.c"), "-o", exe], check=True)
            seed = d / "seed"
            seed.write_bytes(bytes(1 << 20))
            for fenced in (False, True):
                tmp = d / str(fenced)
                tmp.mkdir(mode=0o700)
                rd = tmp / "init.gz"
                rd.write_bytes(newc([
                    ("dev", 0o40755, b"", 0, 0), ("dev/console", 0o20600, b"", 5, 1),
                    ("sys", 0o40755, b"", 0, 0), ("init", 0o100755, exe.read_bytes(), 0, 0),
                    ("fence", 0o100400, str(int(fenced)).encode(), 0, 0),
                ]))
                replay, _ = capture(k, rd, tmp, seed, "POWER_CONTROL=ACK")
                self.assertEqual(replay.writes, 2)
                self.assertEqual(replay.flushes, int(fenced))
                self.assertEqual(replay.live[4096:12288], b"A" * 4096 + b"B" * 4096)
                self.assertEqual(replay.stable[4096:12288], (b"A" if fenced else b"\0") * 4096 + bytes(4096))
                self.assertEqual(replay.dirty, set(range(16 if fenced else 8, 24)))
                # Missing-barrier negative control literally demonstrates a
                # completed write and successful guest-visible read, lost at cut.
                print(f"POWER_CONTROL fenced={int(fenced)} events={replay.writes}/{replay.flushes} "
                      f"volatile_sectors={len(replay.dirty)}", flush=True)


if __name__ == "__main__":
    unittest.main()
