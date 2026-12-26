# Explicit adaptive queue admission

`experimental_redo_epoch_queue_adaptive` requires the existing strict epoch queue. A fresh solitary leader commits directly without intentional gather; actual contention refreshes at most two short gather hints for 100 ms. Existing one-jiffy gather bound, original admission/rounded-disjoint proofs, payload/marker barriers, backpressure and durable ACK are unchanged. Static queue behavior is unchanged. No timing claim from this gate.

Normal module SHA256 `7445a23b0c01848457db7517a49bf93c3868bebf50b845b09e3a1c60c73beb38`, warning-free Kbuild on 7.3.8-arch1-1; independent pure parser 151 passed (2 old ignored). Actual disposable guest gate `tmp/redo-adaptive-suite-ih7g6m4g`, `tmp/adaptive-suite.log`, exact native RO readback and raw images:

| case | direct/gather/hint | partial members / checked boundary RMW reads |
|---|---:|---:|
| fresh serial 16 writes | 16/0/0 | 0/0 |
| same owner 128 partial | 0/21/4 | 126/252 |
| aligned control | 1/17/6 | 0/0 |
| cross-owner 128 partial | 0/18/4 | 128/256 |
| two nonoverlapping bytes in same rounded image | 0/2/1 | 0/0 |

The last control stays two exact singleton epochs. All cases retain the exact same synchronous durability fence, final drain, storage bounds and native contents. This is an experimental scheduling policy, not production readiness or throughput evidence.
