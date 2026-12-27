#!/usr/bin/env python3
"""Normal native handoff for both aligned and matched-terminal DATA endpoints."""
import sys
import extent_io as extent
import tail_gate
import stamped_positive,tail_exact
class Partial:
 fw=tail_gate.fw;rg=fw.rg
 prep=staticmethod(tail_gate.prep);wire=staticmethod(tail_gate.wire)
 @staticmethod
 def build(dst):return extent.build(dst,tail_gate)
if __name__=='__main__':
 if sys.argv[1:] == ['aligned']:stamped_positive.run(extent)
 elif sys.argv[1:] == ['eof']:tail_exact.run(Partial)
 elif sys.argv[1:] == ['latin']:
  import stamped_stream
  stamped_stream.run(extent=True)
 else:raise SystemExit('specify aligned, eof or latin; no external image is accepted')
