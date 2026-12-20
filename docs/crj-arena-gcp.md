# Does changing the posting representation help?

This experiment isolates the adjacency representation in
[posting-union CRJ](crj-adaptive-postings.md). Every pair of matched
policies must produce identical demand shapes, rounds, acquisitions,
reuses, edge deliveries and logical work before timing comparisons.
A second check matches HTTP to embedded Rust. A closure proof can
change the search schedule, so each representation is measured with
closure proofs disabled and enabled. The scheduler is fixed within
each comparison.

```mermaid
flowchart LR
  subgraph Before
    A[Role cursor] --> B[Item hash table] --> P[Immutable posting]
  end
  subgraph After
    C[Role cursor] --> H[Per-list header] --> V[Contiguous values]
    H --> P2[Immutable posting]
  end
  B & V --> S[Same discoveries and certificates]
```

## Controls

The [frozen control](https://github.com/odysa/triplelight/commit/adf1826bb29dd4ffcf7e0fd0198b901e267dfd56)
and [experimental executable](https://github.com/odysa/triplelight/commit/f90406b85d73aa3e43271deec1dcd7bb2455f94f)
ran on the same boot of a four-vCPU N2 high-memory instance. All 29,634
attempts completed, including diagnostic and warmup calls. Each diagnostic
checks a graph-derived answer. Timed blocks reverse the policy order,
with one warmup and three measured calls per visit. The trials set four
Rayon threads, a 128 MiB cache, a 256 MiB query limit and a ten-second
timeout. These are warm synthetic measurements with uncontrolled OS
pages. The [ledger](../bench/results/crj-posting-arena) includes the
untimed tiny and training diagnostics.

## Within-scheduler effects

Each cell gives the geometric mean per-query time ratio of item table
to contiguous storage. Values below one favor the item table. The last
two columns compare representations after enabling closure proofs in
both arms.

| Cases | Interface | Paired | Meeting | Paired + closure | Meeting + closure |
|---|---|---:|---:|---:|---:|
| Held, 54 | Rust IDs | 1.022 | 0.968 | 0.968 | 1.006 |
| Held, 54 | HTTP | 1.019 | 0.999 | 1.006 | 1.012 |
| Tails, 15 | Rust IDs | 1.188 | 1.064 | 1.142 | 1.053 |
| Tails, 15 | HTTP | 1.053 | 1.048 | 1.100 | 1.069 |
| Tradeoff, 6 | Rust IDs | 0.950 | 0.986 | 0.951 | 0.932 |
| Tradeoff, 6 | HTTP | 0.980 | 0.966 | 0.995 | 0.972 |

The tail fixture benefits most. In paired search all 15 embedded
cases improve. Only 5 of 15 improve on HTTP despite the positive
geometric mean. The largest tracked scratch allocation falls from
5,922,832 to 3,699,728 bytes in both search policies on that suite.
Held pairing falls from 7,671,872 to 6,377,504 bytes, while held
meeting changes from 3,227,680 to 3,215,392. These are maxima of
executor reservations. Whole-worker RSS includes other costs.

Every aggregate tradeoff comparison above regresses. Comparing
`union-meeting` directly to `arena-seal-meeting` on the tradeoff
cases would suggest a 2.396× embedded improvement. Holding closure
proofs fixed instead yields 0.932×. The large apparent gain comes
from changing the proof policy. This result argues for reporting
representation and scheduler changes separately. The two timed blocks
are insufficient to resolve small effects. All per-case losses remain
in [effects.json](../bench/results/crj-posting-arena/effects.json).

## Reproduction

Use the [locked build procedure](crj-adaptive-postings.md) at the two
commits above. Pass separate binary directories and a new scratch
directory to the last command. The replay commands require only the
repository and Python.

```bash
set -eo pipefail
d=bench/vldb/crj
r=bench/results/crj-posting-arena
python3 -B "$d/replay_campaign.py" "$r" | cmp - "$r/summary.json"
python3 -B "$d/priced_effects.py" "$r" | cmp - "$r/effects.json"
bash "$d/arena_campaign.sh" "$BASE" "$CANDIDATE" "$NEW"
```

## Latency, throughput and worker memory

The table reports pooled request milliseconds, successful timed
requests per summed timed second and peak worker RSS in MiB. Main,
paired and meeting provide external controls for these matched pairs.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.360 | 30.537 | 325.736 | 84.0 | 27.0 |
| held | Rust | paired | 0.217 | 23.791 | 173.063 | 208.9 | 33.5 |
| held | Rust | union-paired | 0.230 | 19.183 | 174.550 | 201.4 | 41.5 |
| held | Rust | arena-paired | 0.231 | 21.038 | 174.228 | 207.7 | 35.3 |
| held | Rust | seal-paired | 0.228 | 19.287 | 172.922 | 201.8 | 41.4 |
| held | Rust | arena-seal-paired | 0.240 | 21.010 | 174.351 | 207.7 | 35.4 |
| held | Rust | meeting | 0.220 | 3.916 | 173.857 | 239.6 | 31.4 |
| held | Rust | union-meeting | 0.231 | 3.968 | 172.863 | 242.2 | 32.4 |
| held | Rust | arena-meeting | 0.234 | 3.947 | 173.195 | 241.4 | 31.4 |
| held | Rust | seal-meeting | 0.224 | 3.904 | 172.847 | 242.0 | 32.4 |
| held | Rust | arena-seal-meeting | 0.230 | 3.988 | 173.238 | 240.9 | 31.4 |
| held | HTTP | main | 0.928 | 31.384 | 358.675 | 73.8 | 81.3 |
| held | HTTP | paired | 0.764 | 25.860 | 170.240 | 186.7 | 88.1 |
| held | HTTP | union-paired | 0.752 | 21.693 | 169.564 | 183.2 | 77.6 |
| held | HTTP | arena-paired | 0.737 | 22.381 | 171.086 | 189.1 | 100.2 |
| held | HTTP | seal-paired | 0.747 | 21.417 | 168.186 | 182.0 | 91.4 |
| held | HTTP | arena-seal-paired | 0.743 | 22.698 | 169.500 | 190.1 | 100.4 |
| held | HTTP | meeting | 0.707 | 5.558 | 168.530 | 219.5 | 89.7 |
| held | HTTP | union-meeting | 0.740 | 5.300 | 170.220 | 217.5 | 76.0 |
| held | HTTP | arena-meeting | 0.758 | 5.541 | 172.571 | 211.7 | 84.9 |
| held | HTTP | seal-meeting | 0.762 | 5.288 | 170.568 | 216.9 | 86.6 |
| held | HTTP | arena-seal-meeting | 0.748 | 5.208 | 172.458 | 215.6 | 84.6 |
| tails | Rust | main | 0.357 | 9.528 | 10.025 | 439.3 | 21.5 |
| tails | Rust | paired | 0.494 | 7.209 | 7.783 | 458.9 | 33.3 |
| tails | Rust | union-paired | 0.554 | 13.185 | 16.271 | 395.7 | 45.2 |
| tails | Rust | arena-paired | 0.370 | 9.552 | 11.232 | 500.0 | 33.3 |
| tails | Rust | seal-paired | 0.206 | 13.759 | 16.808 | 572.6 | 47.3 |
| tails | Rust | arena-seal-paired | 0.179 | 9.677 | 10.607 | 727.1 | 33.4 |
| tails | Rust | meeting | 0.545 | 8.167 | 8.576 | 410.1 | 33.4 |
| tails | Rust | union-meeting | 0.415 | 14.682 | 16.159 | 416.5 | 41.3 |
| tails | Rust | arena-meeting | 0.393 | 10.241 | 11.455 | 480.4 | 33.3 |
| tails | Rust | seal-meeting | 0.208 | 15.025 | 17.317 | 618.2 | 47.3 |
| tails | Rust | arena-seal-meeting | 0.222 | 10.466 | 11.405 | 820.4 | 33.3 |
| tails | HTTP | main | 0.932 | 10.680 | 11.353 | 358.9 | 53.2 |
| tails | HTTP | paired | 0.963 | 8.474 | 9.114 | 351.4 | 89.6 |
| tails | HTTP | union-paired | 1.070 | 14.881 | 17.093 | 337.6 | 107.5 |
| tails | HTTP | arena-paired | 1.028 | 10.464 | 11.194 | 386.2 | 89.4 |
| tails | HTTP | seal-paired | 0.941 | 15.902 | 20.030 | 380.0 | 123.6 |
| tails | HTTP | arena-seal-paired | 0.951 | 11.359 | 12.322 | 501.4 | 81.7 |
| tails | HTTP | meeting | 0.995 | 9.427 | 9.557 | 322.4 | 89.7 |
| tails | HTTP | union-meeting | 1.043 | 15.495 | 17.306 | 327.0 | 103.5 |
| tails | HTTP | arena-meeting | 0.982 | 11.512 | 12.913 | 354.2 | 91.7 |
| tails | HTTP | seal-meeting | 0.896 | 16.739 | 19.041 | 437.7 | 121.6 |
| tails | HTTP | arena-seal-meeting | 0.870 | 12.354 | 13.199 | 554.5 | 77.6 |
| tradeoff | Rust | main | 0.384 | 11.345 | 11.834 | 404.2 | 16.8 |
| tradeoff | Rust | paired | 0.395 | 2.570 | 2.654 | 950.9 | 18.8 |
| tradeoff | Rust | union-paired | 0.918 | 12.388 | 15.834 | 222.2 | 28.9 |
| tradeoff | Rust | arena-paired | 0.957 | 12.532 | 12.695 | 219.0 | 24.8 |
| tradeoff | Rust | seal-paired | 0.431 | 2.275 | 2.400 | 1033.5 | 18.8 |
| tradeoff | Rust | arena-seal-paired | 0.448 | 1.938 | 2.090 | 1024.7 | 14.7 |
| tradeoff | Rust | meeting | 0.448 | 2.858 | 2.963 | 858.2 | 18.9 |
| tradeoff | Rust | union-meeting | 1.057 | 13.427 | 13.599 | 205.8 | 28.9 |
| tradeoff | Rust | arena-meeting | 1.025 | 13.828 | 14.376 | 200.0 | 24.8 |
| tradeoff | Rust | seal-meeting | 0.466 | 2.436 | 2.679 | 950.8 | 18.8 |
| tradeoff | Rust | arena-seal-meeting | 0.482 | 2.253 | 2.324 | 935.0 | 14.8 |
| tradeoff | HTTP | main | 1.231 | 11.541 | 11.659 | 337.7 | 39.0 |
| tradeoff | HTTP | paired | 1.211 | 3.616 | 3.772 | 543.2 | 61.3 |
| tradeoff | HTTP | union-paired | 1.637 | 13.676 | 14.355 | 192.4 | 79.1 |
| tradeoff | HTTP | arena-paired | 1.743 | 13.698 | 14.597 | 188.9 | 71.2 |
| tradeoff | HTTP | seal-paired | 1.190 | 3.921 | 4.211 | 538.3 | 67.3 |
| tradeoff | HTTP | arena-seal-paired | 1.216 | 3.318 | 3.396 | 577.2 | 59.3 |
| tradeoff | HTTP | meeting | 1.229 | 3.822 | 4.021 | 523.4 | 59.2 |
| tradeoff | HTTP | union-meeting | 1.626 | 14.881 | 15.940 | 178.1 | 75.1 |
| tradeoff | HTTP | arena-meeting | 1.840 | 14.705 | 15.115 | 176.6 | 71.4 |
| tradeoff | HTTP | seal-meeting | 1.051 | 3.930 | 4.148 | 541.0 | 67.2 |
| tradeoff | HTTP | arena-seal-meeting | 1.199 | 3.551 | 3.837 | 555.0 | 59.4 |
