# Independent OPTIONAL COUNT checks over the WDBench graph

The same query body can have a large explicit answer and a small
count. The [earlier screen](optional_mass.md) used lengths from
the same engine. Here an independent engine completed the original
SELECT. The new request replaces only the projection with one
global COUNT. All four schedules use the same ID worker and disk
snapshot. Limits, input hashes and traversal order were fixed
before opening the store.

## Evidence before and after

```mermaid
flowchart LR
    subgraph Before
        A[Prior embedded SELECT lengths] --> B[Same-engine COUNT check]
    end
    subgraph After
        C[Mapped Jena SELECT receipts] --> D[Complete independent lengths]
        E[Pinned grammar and scope] --> F[Freeze rank order and four rotations]
        D --> F
        F --> G[Read-only COUNT worker]
        G --> H[Typed scalar and resource verification]
        H --> I[Separate aggregate reports and private evidence hashes]
    end
```

## Frozen protocol

Use the [wave 75 inputs](../../results/vldb-wave75/coverage.md)
with the mapped graph. Keep the [pinned query parser](factor_scope.py)
and the [single-base](factor_union.md) and [joined-base](factor_joined.md)
eligibility tests. Among the 291 eligible COUNT mirrors with a
repeatable OPTIONAL, Jena supplied 88 complete SELECT lengths.
The ID sidecar agrees on all 88. Preserve two groups throughout.

| Original reference | Single | Multiple | Joined | Total | Rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matching full typed bags | 22 | 19 | 36 | 77 | 159,010 |
| Full lengths with unsupported blank-node comparison | 3 | 3 | 5 | 11 | 284,565 |

A complete Jena length requires a normal completed response. The
[count sidecar](counts.py) retains the 11 lengths from complete
responses where blank-node labels prevented a typed comparison.
They certify the integer cardinality only. Capped streams and
partial counts have no place in either group. This test exercises
different projections and leaves the original benchmark's
completion numbers unchanged.

The [registration](../../results/optional-verified/schedule.json)
covers 352 requests. Sort by ascending SHA-256 of the original
case key. Partition by zero-based rank modulo four. Within each
partition use increasing rank. Start with direct, exceptions, race
and joined and rotate left by the partition number. Start a new
worker per arm and partition. If a worker is killed, preserve the
attempt and continue at the next request with a fresh worker.
No retries or replacements are permitted in this capture.

Every worker uses one Rayon thread, 64 MiB cache, 128 MiB query
budget, three seconds of engine time and two seconds of supervisor
grace. A separate monitor checks a 64 MiB scratch limit. The
supervisor allows sixty seconds at startup, checks the graph
cardinality and hashes the disk manifest before and after the
screen. Stop new attempts with 90 seconds left in the allocated
window or below 15 GiB free plus the scratch allowance, recording
unstarted assignments. Use one low-priority worker on the shared
host. No elapsed or CPU comparison is planned.

Verify the complete JSON document, including the exact lexical
integer, XSD datatype, single binding and projection name.
Preserve the raw worker response privately before checking the
trace. Retain every failed attempt and every resource refusal.
A missing complete plan trace cannot identify an interrupted
schedule. Check logical bounds only on jointly completed,
fully traced cases. Report comparisons on each available pair
as well, with separate missing counts. Every number concerns
the fixed diagnostic subset. No query identifier influences
operator selection.

The exact assignment digest over the ordered partition, arm, query
digest and integer tuples is
`c12112dcb112182f9bf73537826e268fe9109842662ffb9949fa014a9f046f17`.
The registration file SHA-256 is
`c15dcbe4a2a469f9206e0a1a778cdeada41c3532bdde695721574c16ed31326a`.

## Reproduction

Use worker revision `9e751d7edd3b94842631a9883f112c8fd2cf88f4`
in a clean checkout. Set `WORKER` to an empty private directory.

```sh
B=bench/vldb/wdbench
git rev-parse HEAD > "$WORKER/revision"
CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 cargo +1.100.0 build --offline --locked --release \
  --manifest-path "$B/Cargo.toml" --target-dir "$WORKER/target" --bin wdbench-ids --features runtime-probe
cp "$WORKER/target/release/wdbench-ids" "$WORKER/"
(cd "$WORKER" && shasum -a 256 revision wdbench-ids > checksums)
```

At the evidence revision set `QUERIES` to the pinned source root,
`STORE` to the read-only four-order store and `OUT` to an empty
private directory. Set `STOP` to the UTC end of the intended
read-only window in `YYYY-MM-DDTHH:MM:SS` format.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-verified
R=bench/results/vldb-wave75
python3 -B "$B/factor_verified.py" register "$QUERIES" "$R" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B "$B/factor_verified.py" capture "$QUERIES" "$R" "$OUT/schedule.json" \
  --worker "$WORKER" --store "$STORE" --private "$OUT/private" --stop "$STOP"
python3 -B "$B/factor_verified.py" reduce "$QUERIES" "$R" "$OUT/report.json" --private "$OUT/private"
python3 -B -m unittest discover -s "$B" -p test_factor_verified.py
```

Replaying the same private ledgers should reproduce the report
byte for byte. A fresh run can have different completion outcomes
and receipt hashes. The private archive checksum covers the sorted
file sequence, including private timings, traces and raw scalar
responses. A separate digest covers normalized status and resource
records in assignment order.

## Read-only diagnostic

The [public aggregate](../../results/optional-verified/report.json)
covers every frozen assignment. The worker used revision
`9e751d7edd3b94842631a9883f112c8fd2cf88f4` under protocol
`2bde237a43e9e056b3ae6909dd5440b379a300db`. All 348 completed
responses matched the expected typed integer. Four exception
attempts reached the engine deadline. The primary group had two
of those timeouts on multiple-posting cases and one on a joined
case. The supplemental group had one on a multiple-posting case.
Direct, race and joined completed every assignment in both groups.

Most primary cases regressed in probes against direct. The joined
schedule made more calls in 43 of 77 primary cases and 10 of 11
supplemental cases. The primary aggregate fell by 5.5 percent.
The supplemental aggregate rose by 21.9 percent. Rows in the
table compare joined with direct using every assignment. The
schedule column gives total probes including all applicable
component strategies selected by `TL_OPTIONAL_MASS=joined`.

| Reference | Eligible shape | Cases | Direct | Joined schedule | Fewer | Equal | More |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary | Single | 22 | 27,504 | 27,410 | 5 | 5 | 12 |
| Primary | Multiple | 19 | 186,937 | 85,908 | 3 | 4 | 12 |
| Primary | Joined | 36 | 2,629,498 | 2,574,296 | 5 | 12 | 19 |
| Primary | All | 77 | 2,843,939 | 2,687,614 | 13 | 21 | 43 |
| Supplemental | Single | 3 | 189,272 | 229,966 | 0 | 0 | 3 |
| Supplemental | Multiple | 3 | 367,691 | 448,117 | 1 | 0 | 2 |
| Supplemental | Joined | 5 | 1,118,906 | 1,364,978 | 0 | 0 | 5 |
| Supplemental | All | 11 | 1,675,869 | 2,043,061 | 1 | 0 | 10 |

The primary group had 68 activated intersections including 32
joined bases. All 11 supplemental cases activated, including
five joined bases. A syntactic opportunity can encounter an
empty mandatory domain or a missing constant. In the five
supplemental joined bases there were 95,801 meetings on 99,479
live roots. This high overlap leaves little room for skipping
whole intervals and each aligned degree still needs a count.

Against race the joined policy used fewer calls on 69 primary
cases and tied on eight. On the supplemental cases all eleven
used fewer. The 74 primary cases where all four methods completed
had 2,568,472 joined probes against 856,732,591 for exceptions.
The ten complete supplemental comparisons had 2,021,561 joined
probes against 111,964,622 for exceptions. The three primary
and one supplemental cases censored by the exception deadline
are excluded only from comparisons needing that method's full
work. All jointly observed calls obeyed the applicable logical
bounds. These ratios provide no estimate of a latency ratio.

All 352 attempts have complete memory records. No trace was
malformed. All completed responses have a plan. The four engine
timeouts have no completed operator trace. Peak reservations
were at most 640 bytes in the joined mode and 448 bytes in the
other modes. Each success recorded three materialized rows and
each timeout recorded zero. There were no flat rows, spills,
head refusals or recorded reservation refusals. The ledger
excludes storage caches and runtime memory outside the query
budget. These diagnostic results concern COUNT mirrors on the
mapped graph. The workload's original SELECT outcomes, remaining
unknown lengths and full-corpus completion totals are unchanged.
