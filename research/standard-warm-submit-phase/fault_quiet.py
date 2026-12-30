#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat the exact prior ordinary I/O negatives with cold wave and quiet WB trace."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-session-fast'
p=P/'fault_fast.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='4ce05e8183a5f76ab5d4cff3bbbf0aa7ce36edd99596123135a9d364a56e7fe2'
t=raw.decode()
c=(P/'fault_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='27277974ac2b5de45bf0ac94b9c16f7ac62e1d39ed11eaa66063739513cb47f4'
src=c.decode();assert src.count('standard_normal_contract_fast=1')==1
src=src.replace('standard_normal_contract_fast=1','standard_normal_contract_fast=1 standard_cold_wave=1 standard_quiet_wb=1')
anchor="        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'fault_guest.c'),'-o',str(exe)],check=True)"
assert t.count(anchor)==1
t=t.replace(anchor,"        guest=exe.with_suffix('.c');guest.write_text(src)\n"+anchor.replace("str(H/'fault_guest.c')","str(guest)"))
exec(compile(t,str(p),'exec'),globals())
