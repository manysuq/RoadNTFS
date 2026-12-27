#!/usr/bin/env python3
"""Build a test-only stdin/stdout adapter against the actual kernel parser."""
from pathlib import Path
import tempfile,subprocess as sp,sys,shlex,os
here=Path(__file__).resolve().parent;base=here.parent.parent
with tempfile.TemporaryDirectory(prefix='rntfs-private-record-build-') as name:
    dest=Path(name)
    for p in base.glob('*.rs'):
        if p.name!='parser.rs':(dest/p.name).symlink_to(p)
    for f in ('pool.rs','pool_record.rs'):(dest/f).symlink_to(here/f)
    src=dest/'parser.rs';src.write_text((base/'parser.rs').read_text()+'\n'+(here/'pool_record_host.rs').read_text())
    sp.run([os.environ.get('RUSTC','rustc'),'--edition','2021','-Awarnings','-O',*shlex.split(os.environ.get('POOL_RUSTFLAGS','')),str(src),'-o',str(Path(sys.argv[1]).absolute())],check=True)
