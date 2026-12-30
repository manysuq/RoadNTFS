#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Conditional serial/aggregate accounting, no new measured timing."""
import hashlib,json,math
from pathlib import Path
source=Path(__file__).resolve().parent.parent/'standard-native-pin-budget'/'budget.json';raw=source.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9fbaa3453d91ae064987372178c2911605230c5e8517edaecc952d679e1130b4'
print_source=json.loads(raw)['cases']
def main():
    prior={}
    for key,c in print_source.items():
        n=64 if key.startswith('g1-') else 16;p=c['arms']['ordinary-scatter-compiled-wave']['pairs'];assert {x['stock_flushes'] for x in p}=={n+1}
        prior[key]=dict(serial_fsync_groups=n,actual_stock_flushes=n+1,stock_median_warm_ms=c['stock_warm_ms']['median'],best_existing_road_warm_ms=c['arms'][c['best_observed_median_mode']]['warm_ms']['median'])
    rows=[]
    for k in (1,2,4,8,16):
        # Hypothetically 64 authority/native slots, k already-live current
        # cohort authorities all fit contiguous protected set, no colder pin.
        K=((64-k)//k)*k;assert K>0
        phases=2/k+3/K
        counts=lambda n:2*math.ceil(n/k)+3*((n-1)//K)
        rows.append(dict(simultaneous_ready_members=k,individual_critical_dependencies=2,
            assumed_ledger_and_native_slots_each=64,live_current_cohorts=k,whole_batches_per_checkpoint=K//k,members_per_checkpoint=K,
            aggregate_phase_dependencies_per_member=round(phases,6),metadata_bytes_per_member=round(12288+16384/K,3),metadata_bytes_per_batch=12288*k,
            ideal_aggregate_members_per_second_at_phase_ms={str(t):round(1000/(t*phases),3) for t in (0.1,0.35,1)},
            minimum_single_batch_member_latency_ms_at_phase_ms={str(t):2*t for t in (0.1,0.35,1)},
            idealized_concurrent_64_member_phase_count=counts(64),idealized_concurrent_16_member_phase_count=counts(16)))
    print(json.dumps(dict(scope='arithmetic only; serial historical comparator not concurrent benchmark; full ready independent batches and conditional native capacity',historical=prior,rows=rows),indent=2,sort_keys=True))
if __name__=='__main__':main()
