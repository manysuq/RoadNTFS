#!/usr/bin/env python3
"""Same alternating sparse workload; additionally measure cold mount/open and
its sector reads. Full target checks on a 16 MiB session are not free."""
from pathlib import Path
import tempfile
import super_gate as sg
import range_bench as base
def main():
    old=base.HERE
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);s=(old/'range_bench_init.c').read_text()
        s=sg.R(s,' ck(!mount("/dev/vda"', ' struct io boot=used();uint64_t begin=ns();\n ck(!mount("/dev/vda"')
        s=sg.R(s,'total_flushes=%llu\\n",', 'total_flushes=%llu mount_open_ns=%llu mount_open_rd=%llu mount_open_wr=%llu mount_open_flushes=%llu mount_to_drain_ns=%llu\\n",')
        s=sg.R(s,'z.wr-p.wr,z.fl-p.fl);','z.wr-p.wr,z.fl-p.fl,(unsigned long long)(start-begin),p.rd-boot.rd,p.wr-boot.wr,p.fl-boot.fl,(unsigned long long)(end-begin));')
        (t/'range_bench_init.c').write_text(s);base.HERE=t
        try:base.bench(3,generator=sg.generate,builder=sg.instrument)
        finally:base.HERE=old
if __name__=='__main__':main()
