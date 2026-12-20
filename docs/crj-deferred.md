# When can a paired search leave work unpaid?

A paired reachability join reads two events for every unresolved pivot.
One can already decide the pivot. The operator here leaves its mate
unread until a future request actually needs it. The
[proof and offline comparisons](crj-deferred-theory.md) distinguish
unrestricted prefixes, eager deadlines, and single-event debt.

## Architecture and controls

```mermaid
flowchart LR
  subgraph Before
    D[Unresolved pair] --> B[Two cursor steps] --> P[Proof test]
  end
  subgraph After
    R[Demand] --> K[Retained proof]
    K -->|Unknown| L[Scheduler debt bitmap]
    L -->|Repay when needed| E[Physical cursor]
    L -->|Caught up| O[Choose opener]
    O --> E --> A[Proof after each step]
    A -->|Decisive opener| T[Record mate debt]
    A -->|Unknown| L
    A -->|Decided| W[Replay original witnesses]
    T --> W
  end
```

`TL_CRJ` selects a policy at worker start. The cursor owns physical
discoveries. A separate ledger allocates one bit per opened role-root,
growing on the first deferral using the query reservation. A memory
refusal discards the speculative batch. The planner, input rows,
zero-length domain tests, predicate lookup, active graph and SPARQL
bag replay are unchanged. Each new request checks old discoveries and,
when enabled, meetings before paying any debt. Forward debts are
settled before reverse ones. No omitted step can certify an answer.

| Policy | Test | Opener |
|---|---|---|
| `paired` | Direct | Both mandatory |
| `defer-direct` | Direct | Forward |
| `meeting` | Direct or intersection | Both mandatory |
| `defer-forward` | Direct or intersection | Forward |
| `defer-reverse` | Direct or intersection | Reverse |
| `defer-reuse` | Direct or intersection | More prior cursor work, forward on ties |
| `defer-degree` | Direct or intersection | Smaller first posting, forward on ties |

Use the two static controls to evaluate a fair opening bit exactly by
averaging their work over a fixed demand stream. The implementation
does not sample a new bit per pair. The proof gives an expected factor
of $3/2$ against the hindsight **terminal** optimum. The event bound
against unrestricted prefix purchases is still two. Neither claim
includes runtime, sorting, probe prices, memory replacement or a
producer that changes its request order adaptively.

## Paired GCP experiment

The measured source `80fd82da` and the reference `26731d2a` ran on
one n2-highmem-4 boot with four threads, a 128 MiB cache, a 256 MiB
query limit, statistics off and a 10 s timeout. The final implementation
moves the debt bitmap from the physical side to the scheduler. The
measurements refer to the earlier build. Replays check the original
records and the Rust tests check the new module boundary.

We generated the registered tiny, training and held-out suites and
ran separate diagnostics for each arm and interface. Held-out timings
used two rotated mirrored blocks with a fresh worker per position,
one warm-up and three measured repetitions. All **19,800 attempts**
matched independently computed typed bags. The 54 held-out cases
include six ineligible controls. Per-case median latencies are pooled
within block, then across blocks. Each geometric mean uses all cases,
including losses. Values above one favor deferral.

| Arm | Events | Edges | Deferred | Repaid | Extra degree probes | Rust ratio (wins) | HTTP ratio (wins) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Paired | 500,136 | 354,885 | 0 | 0 | 0 | control | control |
| Direct | 498,729 | 353,859 | 1,419 | 12 | 0 | 1.048 (41) | 1.021 (32) |
| Meeting | 149,682 | 75,678 | 0 | 0 | 0 | control | control |
| Forward | 148,959 | 75,318 | 735 | 12 | 0 | 0.988 (24) | 1.011 (31) |
| Reverse | 148,977 | 75,330 | 915 | 210 | 0 | 0.965 (29) | 1.007 (30) |
| Reuse | 148,962 | 75,318 | 732 | 12 | 0 | 0.999 (29) | 1.008 (35) |
| Degree | 148,956 | 75,312 | 912 | 186 | 3,198 | 0.996 (27) | 0.995 (27) |

The direct comparison uses paired as control. All other policies use
meeting. Each policy had 30 common domain probes. The event reduction
in meeting mode was below 0.5%. Reverse saved 705 events but its
geometric mean fell below one in Rust. `nonempty-return-16` fell to
0.687×. Summed Rust medians moved only from 214.183 to 213.908 ms.
These few blocks cannot support a general latency improvement. See
[per-query regressions](../bench/results/crj-deferred/effects.json)
and [all recorded timings](../bench/results/crj-deferred/summary.json).

Pooled request milliseconds, sequential timed calls per summed wall
second and maximum worker RSS in MiB follow. These are warm synthetic
trials. Diagnostics and worker restarts are excluded from QPS.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.361 | 30.129 | 345.985 | 80.6 | 26.7 |
| held | Rust | disabled | 0.355 | 30.312 | 345.149 | 79.9 | 27.3 |
| held | Rust | paired | 0.236 | 23.095 | 171.791 | 206.9 | 33.5 |
| held | Rust | defer-direct | 0.225 | 23.171 | 171.848 | 208.7 | 31.4 |
| held | Rust | meeting | 0.230 | 4.148 | 171.421 | 241.0 | 31.4 |
| held | Rust | defer-forward | 0.218 | 4.142 | 172.666 | 237.6 | 31.5 |
| held | Rust | defer-reverse | 0.219 | 4.072 | 172.004 | 242.0 | 31.4 |
| held | Rust | defer-reuse | 0.218 | 4.113 | 172.712 | 241.4 | 31.4 |
| held | Rust | defer-degree | 0.226 | 4.090 | 172.592 | 239.8 | 31.5 |
| held | HTTP | main | 0.936 | 31.368 | 352.865 | 75.7 | 80.9 |
| held | HTTP | disabled | 0.925 | 30.825 | 352.173 | 76.1 | 81.4 |
| held | HTTP | paired | 0.717 | 25.301 | 175.542 | 184.5 | 90.4 |
| held | HTTP | defer-direct | 0.709 | 24.177 | 178.395 | 186.3 | 71.4 |
| held | HTTP | meeting | 0.709 | 5.216 | 175.331 | 211.8 | 86.0 |
| held | HTTP | defer-forward | 0.695 | 5.445 | 176.586 | 213.4 | 91.5 |
| held | HTTP | defer-reverse | 0.695 | 5.515 | 176.035 | 213.2 | 91.6 |
| held | HTTP | defer-reuse | 0.706 | 5.202 | 175.804 | 213.9 | 91.1 |
| held | HTTP | defer-degree | 0.720 | 5.133 | 175.414 | 211.4 | 91.6 |

## Real demand and limitations

On the ten eligible WDBench cases over 1,253,567,798 triples, all
seven local controls reproduced 732,075 typed rows under expanded
limits. Reverse saved 8,937 of 666,578 events, **8,857 from a single
query**. Degree saved another 226 events and added 41,024 probes.
The [independent work replay](../bench/results/crj-deferred-wd/README.md)
also gives per-query ratios against the original min-cut optima.
This evidence measures work under controlled input order. It provides
no cold-cache, full-corpus or service speed claim.

## Reproduction

```sh
d=bench/vldb/crj
r=bench/results/crj-deferred
python3 -B -m unittest discover -s "$d/deferral" -t .
python3 -B "$d/replay_campaign.py" "$r" | cmp "$r/summary.json" -
python3 -B "$d/deferred_effects.py" "$r" | cmp "$r/effects.json" -
python3 -B "$d/corpus_deferred.py" report "$r-wd/ledger.json" --verify "$r-wd/report.json"
bash "$d/deferred.sh" "$base" "$candidate" "$scratch"
```

Only the last line requires fresh [pinned binary directories](crj-producers.md#reproduction-and-independent-validation)
and an unused Linux scratch directory. The [verification appendix](crj-deferred-theory.md#what-the-verification-exercised)
lists the exhaustive runs and counterexample generators.
