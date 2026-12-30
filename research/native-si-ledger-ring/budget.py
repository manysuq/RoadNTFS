#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Conditional algebra, not measured new throughput."""
import hashlib,json
from pathlib import Path
src=Path(__file__).resolve().parent.parent/'standard-native-pin-budget'/'budget.json'
raw=src.read_bytes();assert hashlib.sha256(raw).hexdigest()=='9fbaa3453d91ae064987372178c2911605230c5e8517edaecc952d679e1130b4'
cases=json.loads(raw)['cases']
def counts(n,k,root_phases):
    # Preexisting predecessor and no final clean-close required.
    c=(n-1)//k
    return dict(checkpoints_before_last=c,phases=2*n+root_phases*c,metadata_bytes=12288*n+16384*c)
def round5(x):return round(x,5)
def main():
    hist={}
    for name,c in cases.items():
        n=64 if name.startswith('g1-') else 16
        pairs=c['arms']['ordinary-scatter-compiled-wave']['pairs']
        stock={p['stock_flushes'] for p in pairs};road={p['checked_flushes'] for p in pairs}
        assert stock=={n+1} and road=={n+2}
        best=c['best_observed_median_mode']
        hist[name]=dict(groups=n,stock_flushes=stock.pop(),existing_road_flushes=road.pop(),stock_warm_ms=c['stock_warm_ms']['median'],best_existing_road_warm_ms=c['arms'][best]['warm_ms']['median'])
    rows=[]
    for s,native in [(s,s) for s in (2,4,8,16,32,64,128)]+[(16,4),(64,8)]:
        k=min(s,native)-1
        row=dict(ledger_slots=s,native_evidence_slots=native,ledger_allocation_bytes=(1+s)*4096,
                 abstract_native_evidence_plus_checkpoint_reserve_bytes=(native+4)*4096,
                 generations_per_epoch=k,max_if_one_old_pin=max(0,k-1),
                 optimistic_two_root_only_phases_per_tx=round5(2+2/k),
                 abstract_dep_then_two_roots_phases_per_tx=round5(2+3/k),
                 abstract_metadata_bytes_per_tx=round5(12288+16384/k),
                 g1=counts(64,k,3),g4=counts(16,k,3),
                 g1_stock_flushes=65,g4_stock_flushes=17)
        # Throughput ceiling for serial groups given an illustrative uniform
        # per-phase latency and zero CPU/DATA/transport costs. No prediction.
        row['ideal_serial_groups_per_second_at_phase_ms']={str(t):round5(1000/(t*(2+3/k))) for t in (0.1,0.35,1)}
        rows.append(row)
    print(json.dumps(dict(scope='historical verified QEMU matched workload plus conditional accounting only',historical=hist,
        fixed_checkpoint_bank_pages=2,checkpoint_banks=2,transaction_bytes=12288,abstract_checkpoint_write_bytes=16384,
        initial_authority_extra_phase=1,final_clean_close_not_counted=True,rows=rows),indent=2,sort_keys=True))
if __name__=='__main__':main()
