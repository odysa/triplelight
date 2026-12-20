# Factorized demand over small endpoint domains

A link between two subjects may induce many reachability tests when
either subject has multiple labels. Different links often ask the same
question. The operator below retains a label set per subject and a pair
of masks per distinct outer label. It tests a pair once, at its first
use. This avoids constructing a table of all demand rows. Every
positive solution still retains its original witnesses.

## Architecture

```mermaid
flowchart LR
  subgraph Before
    B[Ordered BGP witnesses] --> F[One CRJ call per row] --> V[Pair verdict table]
  end
  subgraph After
    P[Planner and variable slots] --> A[Eligibility and order proof]
    A --> D[Snapshot and budget]
    D --> L[Rank pages and endpoint masks]
    L --> S[Stream directed links]
    S --> U[Unseen bits in first-use order] --> R[CRJ]
    R --> M[Positive and decided masks]
    M --> W[Replay original bindings]
    D --> C[Closed paths]
    A -->|Decline| B
  end
```

Enable `TL_CRJ=meeting TL_CRJ_FACTOR=1 TL_CRJ_DOMAIN=bits` in a fresh
worker. `scalar` keeps the same column, order and output construction
but issues every demand. Both are opt-in. A physical path receives
only a snapshot, an interrupt and a memory budget. Planning and
variable resolution remain in the query context.

## Eligibility and correctness

The ordered prefix must bind four distinct variables through
`?a L ?x . ?b L ?y . ?a P ?b`, optionally followed by a fixed guard on
`?a` or the same guard on both subjects. The remaining supported
path filters `?x` and `?y` in either direction. The active graph and
bag rules of the enclosing plan still apply. The recognizer checks
the greedy order, predicate cardinalities and the first guarded key
when needed. It declines statistics-driven or wide-table plans and
unproved orders. The [planner](../crates/triplelight-exec/src/path/source/factors/labels.rs)
contains the exact tests.

1. Scan label terms in index order. Rank them from zero through at
   most 127. The set associated with each subject is represented
   exactly, with the low bit corresponding to the smallest label.
2. Visit directed edges in subject and object order. Iterate outer
   labels before neighbors, then inner labels by increasing rank.
   Guards only suppress bindings. For each input witness this yields
   exactly the original ordered list of eligible endpoint pairs.
3. For outer label `i` and inner mask `Y`, test each set bit in
   `Y & !decided[i]`. Record each positive result. Induction on the
   groups shows that all decided entries equal the scalar path
   predicate. The first test of every distinct pair is unchanged.
   Reversing a path swaps its arguments at the test. Nullable identity,
   nonempty cycles and the active graph remain the responsibility of
   the same path evaluator.
4. Iterate `Y & positive[i]` for **each** subject-edge witness.
   Equal endpoint pairs can produce many bindings. No projection,
   duplicate elimination or path-count multiplication is introduced.
   A declined reservation or partial failure discards the staged
   output and uses the existing plan.

For $D$ original demand occurrences, $G$ nonempty groups, $K$ distinct
endpoint pairs and $Z$ emitted bindings, scalar dispatch makes $D$
calls and masks make $K \leq 128^2$. Beyond the input scans and guard
lookups, group resolution uses $O(G+K+Z)$ word operations and the
cost of those $K$ path calls. The fixed relation tables occupy two
arrays of 128 128-bit masks on the stack. They do not store a Cartesian
list of bindings.

Each page spans 256 possible subject IDs. Membership and popcount give
the position in a packed 16-bit code column. A code holds a singleton
rank or an index into a bounded side table of at most 32,640 masks.
Its high bit identifies a guard match. Page and mask capacities, the
bounded current fan, and row staging are charged before use. Highly
scattered subjects, too many multi-label rows, 129 distinct labels or
an oversized fan can force fallback. The implementation also declines
vector capacities beyond the charged layout. This final allocator check
was added after the measured builds. Reservation bytes exclude process
overheads and should be distinguished from whole-worker RSS.

## Same-boot comparisons

[Candidate receipts](../bench/results/crj-domains/summary.json) use
`5184997628a34829da63b65d83bce606a3e5c368` against `26731d2a` on the same
GCP n2-highmem-4 boot. One verified store per suite, four threads,
statistics disabled, a 128 MiB cache, a 128 MiB query limit and 10 s
timeout. Two rotated mirrored blocks used a warm-up and three measured
repetitions per fresh worker. The 16 MiB pressure run used one mirrored
block and one call per order with no warm-up. File pages could still be
warm. Each interface had a separate diagnostic pass.

The 20 small and 20 large cases include repeated and multiple labels,
direction changes, identity, cycles, missing paths, guards, and width
boundaries. All three over-width cases are retained in the timings.
**8,268 of 8,340 attempts** agreed with the independent fixed-point
and bag evaluator. All 72 other attempts hit the memory limit on the
five pressure cases. On each interface the reference, disabled,
meeting and ordinary factorized plans each completed two of five.
Both domain plans completed all five.

| Comparison | Small Rust / HTTP | Large Rust / HTTP | Pressure Rust / HTTP |
|---|---:|---:|---:|
| Meeting to ordinary factorization | 1.034 / 1.059 | 1.222 / 1.160 | incomplete |
| Ordinary factorization to column | 1.248 / 1.091 | 1.104 / 1.061 | incomplete |
| Scalar column to mask | 1.116 / 1.044 | 1.355 / 1.212 | 1.550 / 1.462 |
| Ordinary factorization to mask | 1.392 / 1.139 | 1.495 / 1.285 | incomplete |
| Reference to mask | 2.530 / 1.590 | 5.480 / 3.264 | incomplete |

Ratios use equally weighted cases and within-block median latencies
followed by the median across blocks. On the 18 active large cases
the mask reduced calls from 655,360 to 2,172 without changing the
1,300 traversal events. Scalar to mask won 18/20 Rust and 19/20 HTTP
large cases. On small cases it won 12/20 and 13/20. `overflow-16`
in Rust lost to 0.854× and `star-129` in HTTP to 0.893×. One pressure
case, `both-8192`, fell to 0.948× in Rust. See
[every loss and dispatch counter](../bench/results/crj-domains/effects.json).

Pooled milliseconds, serial calls per summed request second and
maximum worker RSS in MiB follow. These synthetic timings do not
establish a general WDBench effect.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| small | Rust | main | 0.199 | 3.887 | 4.023 | 1172.0 | 35.5 |
| small | Rust | meeting_filter | 0.145 | 0.535 | 0.586 | 3310.8 | 31.6 |
| small | Rust | domain-scalar | 0.101 | 0.491 | 0.530 | 3726.2 | 17.6 |
| small | Rust | domain-bits | 0.092 | 0.299 | 0.360 | 4295.0 | 17.6 |
| small | HTTP | main | 0.660 | 4.798 | 6.189 | 731.8 | 67.1 |
| small | HTTP | meeting_filter | 0.563 | 1.168 | 2.894 | 1292.0 | 73.6 |
| small | HTTP | domain-scalar | 0.505 | 1.296 | 1.381 | 1456.9 | 39.8 |
| small | HTTP | domain-bits | 0.490 | 1.153 | 1.234 | 1519.7 | 39.7 |
| large | Rust | main | 2.154 | 63.689 | 67.473 | 78.7 | 108.4 |
| large | Rust | meeting_filter | 0.741 | 7.660 | 8.742 | 454.8 | 95.8 |
| large | Rust | domain-scalar | 0.617 | 5.881 | 6.277 | 541.6 | 38.5 |
| large | Rust | domain-bits | 0.486 | 2.920 | 3.092 | 821.8 | 38.4 |
| large | HTTP | main | 2.720 | 67.566 | 70.662 | 73.5 | 143.6 |
| large | HTTP | meeting_filter | 1.274 | 9.341 | 11.511 | 350.2 | 158.0 |
| large | HTTP | domain-scalar | 1.313 | 7.715 | 8.278 | 401.6 | 91.5 |
| large | HTTP | domain-bits | 1.121 | 4.817 | 4.996 | 541.9 | 91.7 |

An earlier [pilot](../bench/results/crj-domains-pilot/effects.json)
used `ad1f593a` against `ba0afc6d` with driver `1ca70489`. It had the
same success and failure totals, but the diagnostic flag incorrectly
marked a producer refusal as a non-fallback. Raw records include the
subsequent ordinary execution. The corrected run reports both stages.
The pilot and corrected comparisons are kept separate.

## Billion-triple work check

The [embedded replay](../bench/results/crj-domains/wd.json) used the
verified derived-55-v1 store of 1,253,567,798 triples. These three
queries were selected because they fit the operator. No speed estimate
is inferred from this local check.

| WDBench | Scalar calls | Mask calls | Answer rows |
|---|---:|---:|---:|
| c2rpqs/133 | 3,090,498 | 532 | 234 |
| c2rpqs/132 | 2,969,038 | 494 | 198 |
| c2rpqs/129 | 2,903,812 | 483 | 189 |

Both variants used 10,234 traversal events in total and matched all
621 independent typed rows. The palette width was 114 and the
producer reservation was 36,078,522 bytes per query. The effect here
is fewer calls into the existing certificate table.

## Reproduction

```sh
d=bench/vldb/crj
r=bench/results/crj-domains
python3 -B "$d/replay_campaign.py" "$r" | cmp "$r/summary.json" -
python3 -B "$d/domain_effects.py" "$r" | cmp "$r/effects.json" -
python3 -B "$d/domain_wd.py" "$r/wd.json"
python3 -B "$d/replay_campaign.py" "$r-pilot" | cmp "$r-pilot/summary.json" -
python3 -B "$d/domain_effects.py" "$r-pilot" --pilot | cmp "$r-pilot/effects.json" -
bash "$d/domains.sh" "$base" "$candidate" "$scratch"
RAYON_NUM_THREADS=2 python3 -B "$d/domain_wd.py" fresh.json \
    --binary "$candidate/wdbench-ids" --store "$store" --wd "$wd"
```

The first five checks are offline. Use the
[pinned binary build procedure](crj-producers.md#reproduction-and-independent-validation)
and a fresh Linux scratch path for the synthetic comparison. The
final check also requires the original WDBench query source and the
verified derived store.
