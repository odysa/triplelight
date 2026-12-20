# Deferred closing events on ten WDBench queries

The [public ledger](ledger.json) records seven policies on the same ten
expanded embedded Rust attempts. All 70 complete typed bags agree with the
[independent HDT results](../crj-reference/independent-v1.json), including
709,993 rows for `c2rpqs/143`. Each policy returned 732,075 rows in total.
The [report](report.json) counts the ten eligible batches per policy,
retaining the extra fixed-endpoint dispatch on `c2rpqs/125` separately.
The experiment measures physical search work. It supplies no evidence of
a latency improvement, full-corpus coverage change or HTTP effect.

```mermaid
flowchart TD
    subgraph Before
      T[Private eager transcripts] --> C[Verified direct and meeting prefix optima]
    end
    subgraph After
      D[Private dispatch logs] --> P[Cross-check all batches]
      A[Private attempt receipts] --> P
      P --> L[Public work ledger]
      L --> V[Replay every query and policy]
      H[Independent HDT typed bags] --> V
      C --> V
      V --> R[Per-query savings and conditional ratios]
    end
```

## Observed work

A demand row is a candidate input to reachability. Each arm handled
27,227,058 demand rows across 416,443 distinct pairs. Each event issued
one seek. Edge counts exclude empty steps. An additional degree probe
is a separate operation. Saved events use `paired` for `defer-direct`
and `meeting` for the other deferred policies.

| Policy | Events | Edges | Deferred | Repaid | Saved | Saved excluding /143 | Degree probes | Events / prior OPT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| paired | 668,034 | 414,635 | 0 | 0 | 0 | 0 | 0 | 1.62567 |
| defer-direct | 662,404 | 413,923 | 11,102 | 5,472 | 5,630 | 91 | 0 | 1.61197 |
| meeting | 666,578 | 413,589 | 0 | 0 | 0 | 0 | 0 | 1.62742 |
| defer-forward | 660,948 | 412,880 | 11,028 | 5,398 | 5,630 | 96 | 0 | 1.61367 |
| defer-reverse | 657,641 | 409,394 | 14,711 | 5,774 | 8,937 | 80 | 0 | 1.60560 |
| defer-reuse | 661,084 | 412,957 | 7,041 | 1,547 | 5,494 | 87 | 0 | 1.61400 |
| defer-degree | 657,415 | 409,659 | 17,444 | 8,281 | 9,163 | 118 | 41,024 | 1.60504 |

The direct optimum totals 410,929, the meeting optimum 409,593.
Ratios divide summed physical events by summed optima. The
[prior verifier](../../../docs/crj-prefix-inspection.md) certifies each
optimum separately, including the expanded traces for `c2rpqs/143`.
On these runs the eager arms exactly match the prior event, edge and
round counts on each query. Each deferred arm matches the corresponding
logical round count. Applying the prior optimum to a new run assumes the
same demand set, edge order and certificate model. These logs record
counts without the per-demand transcript, so they cannot independently
establish that assumption.

Opening in reverse saves 1.34% of meeting events. The largest query
accounts for 8,857 of its 8,937 saved events. Without that query the
forward policy saves 16 more events than reverse. Reuse loses to fixed
forward on both events and edges overall. On `c2rpqs/234`, reverse still
needs 358 events against an optimum of 179. Deferral alone does not
justify improving a uniform worst-case factor of two.

Opening by degree saves 226 more events than reverse but visits 265 more
edges and adds 41,024 degree probes. Under a sensitivity model charging
one unit per event plus `x` per degree probe, degree beats reverse only for
`x < 226 / 41024 ≈ 0.00551`. This arithmetic omits CPU scheduling, cache
effects and any extra cost for nonempty edges. Even a favorable outcome
here would need a separate controlled timing study.

## What the receipts prove

Let `r` count logical rounds, `d` deferred second events and `p` subsequent
payments. Each round creates two logical events. A deferral omits one and
a repayment executes one existing obligation. Hence physical events
`n` obey `n + d − p = 2r`. For prior optimum `O` the checker tests
`O ≤ n ≤ 2O − (d − p)`, exactly `n` seeks, and between zero and `d − p`
fewer nonempty edges than the eager run. It checks the identities per
query, so offsetting errors across queries cannot cancel.

There is a further necessary cap. Assume each role-root owes at most one
event, and a new round starts only after paying both pivot roles' earlier
obligations. Direct each terminal unpaid role toward the opposite role
that closed that round. If the opposite role also finishes owing, it
acquired its terminal obligation in a strictly later round. Thus the
arrows are acyclic, each vertex has outdegree at most one and each
nonempty connected component has at least one debt-free vertex. For
`S` source roles, `T` target roles and `c` components, `d − p ≤ S + T − c`.
Source and target roles stay distinct even for the same RDF term.
The ledger allows the weaker check `c ≥ 1`. With a fixed opener all unpaid
events belong to the opposite role, giving the corresponding single-side
cap.

Aggregate meters cannot certify the per-root one-event lag, absence of
duplicate obligations or the timing of payments. For example two unpaid
events could involve two different targets or the same target twice,
leaving identical totals. The cap tests necessary consequences of the
scheduler invariant. Proving that invariant requires the algorithm or a
per-root trace. The verifier rejects any missing attempt, extra dispatch,
fallback, mismatch or unknown field. A failed new capture stays private
for diagnosis and cannot enter this complete-cohort ledger.

## Reproduce

Run from the repository root. The public replay needs only Python and
the checked-in artifacts. It checks reference hashes, replays the prior
cut report, compares each expanded answer and regenerates the report
byte for byte.

```bash
tool=bench/vldb/crj/corpus_deferred.py
results=bench/results/crj-deferred-wd
python3 -B "$tool" report "$results/ledger.json" --verify "$results/report.json"
python3 -B -m unittest discover -s bench/vldb/crj -p test_corpus_deferred.py
```

For fresh measurements use a build with the deferred policies. The
recorded worker came from `80fd82da7a3d1d2c8e94d1211171ad8612536788`.
Set `source` to the pinned [WDBench checkout](../../vldb/wdbench),
`store` to the immutable derived-55-v1 disk base with 1,253,567,798
triples and `private` to a new private directory. Set `worker` to the
absolute path to the `wdbench-ids` executable. The tool checks the
store manifest and the ten prepared query digests. One fresh worker
per policy processes the queries in ledger order, with two Rayon
threads, 1,024 MiB each for cache and query memory, a 60 s timeout,
2 s grace, 200 s startup allowance, 1,000,000 rows and 512 MiB output.
This local diagnostic uses expanded limits without a Linux cgroup.
The command prints a public projection only after all checks pass.

```bash
cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
python3 -B "$tool" capture --source "$source" --store "$store" --binary "$worker" \
    --private "$private" > new-ledger.json
python3 -B "$tool" pack --source "$source" --store "$store" --binary "$worker" \
    --private "$private" > repacked.json
cmp new-ledger.json repacked.json
python3 -B "$tool" report new-ledger.json > new-report.json
```

The private inputs contain the attempt and dispatch streams. The ledger
binds both by SHA-256 and drops times, paths, query text and graph IDs.
The typed hashes and public counters allow independent comparison.
Different builds and new captures change the binary and stream hashes.
The public ledger alone cannot authenticate the private stream contents
or the machine configuration.
