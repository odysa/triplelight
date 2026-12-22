# Four full WDBench sweeps on one boot

We asked whether enabling the integrated CRJ policy on the same build
changes coverage or cost. This [deployment](https://github.com/odysa/triplelight/tree/ed33705aefcbf06dd5332fd5cf146186be2130e9)
compares default execution with `auto`, bit support and closed-component
handling enabled together. It predates the later RDF term corrections.
It does not isolate the contribution of any one switch or measure the
latest branch.

```mermaid
flowchart TB
  subgraph Earlier
    A[Earlier observer] --> B[Ten active requests]
  end
  subgraph Matched
    C[One build and boot] --> D[Two 30-case gates]
    D --> E[Embedded IDs base then integrated]
    E --> F[HTTP integrated then base]
    E & F --> G[All statuses and clocks]
    H[Jena and HDT typed references] --> I[Independent answer checks]
    G --> I
    G --> J[Paired comparisons]
    B --> J
  end
```

Each sweep attempted the same 2,658 cases once on the 1,253,567,798-row
store. The order above is fixed. Opposite policy orders across interfaces
leave cache history, worker age and run order confounded within each
interface. Neither order is an independently controlled cold/warm pair.
The two gates each supplied 13 typed matches and 17 joint nonanswers
per interface. They are excluded from corpus rates.

## Coverage and job cost

Rates divide by elapsed job seconds between whole-second UTC markers.
They include worker resets and gaps between attempts. Assigned time sums
the measured wall clocks for all requests, including failures. The last
two columns give submitted queries and verified answers per job second.

| Surface | Policy | Verified | Rows | Assigned s | Job s | Submitted/s | Verified/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Embedded IDs | Base | 1,209 | 8,866,438 | 3,410.871 | 3,508 | 0.758 | 0.345 |
| Embedded IDs | Integrated | 1,214 | 8,870,802 | 3,068.696 | 3,164 | 0.840 | 0.384 |
| HTTP | Base | 1,211 | 8,880,047 | 2,783.458 | 5,577 | 0.477 | 0.217 |
| HTTP | Integrated | 1,215 | 8,881,584 | 2,721.206 | 5,512 | 0.482 | 0.220 |

No typed answer was lost within either pair. All completed bags matched
independent references including multiplicity. Coverage stayed under 46%.
Of 1,219 independently referenced ordinary cases, 10 and 5 remained
unanswered on IDs, 8 and 4 on HTTP. The two separate challenge cases
`c2rpqs/464` and `c2rpqs/526` supplied no complete typed answer here.
Missing responses cannot verify equivalence.

| Surface | Policy | Memory | Byte cap | Row cap | Timeout | Blank | Starts | Peak cgroup B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Embedded IDs | Base | 751 | 1 | 643 | 10 | 44 | 1 | 12,884,901,888 |
| Embedded IDs | Integrated | 748 | 1 | 644 | 7 | 44 | 1 | 12,884,901,888 |
| HTTP | Base | 752 | 530 | 116 | 5 | 44 | 531 | 7,946,735,616 |
| HTTP | Integrated | 748 | 531 | 116 | 4 | 44 | 532 | 7,957,516,288 |

The protocol sets 100,000 rows, 32 MiB, 60 seconds plus 2 seconds grace,
four Rayon threads, a 6 GiB cache, a 1 GiB query budget and a 12 GiB
cgroup limit without swap. Cgroup peaks include more than process RSS.
The ID workers reached the cgroup ceiling. Neither surface recorded an
OOM kill. An HTTP byte-cap abort incurs a worker restart. Blank denotes
unsupported blank-node cases. See the per-run status ledgers in the six
compressed receipts for each attempt.

## Conditional latency and reversals

Use just the shared typed bags for each interface. Embedded clocks price
the ID call. HTTP clocks price the client request. Neither is the sum of
all failed and successful attempt wall times.

| Surface | Policy | Shared | p50 ms | p95 ms | p99 ms | Total s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Embedded IDs | Base | 1,209 | 3.056 | 852.692 | 8,015.851 | 373.724 |
| Embedded IDs | Integrated | 1,209 | 2.470 | 692.014 | 3,613.786 | 292.096 |
| HTTP | Base | 1,211 | 14.103 | 810.143 | 3,668.352 | 348.449 |
| HTTP | Integrated | 1,211 | 13.816 | 778.806 | 3,102.623 | 351.100 |

IDs improved on 829 shared answers and slowed on 380. The largest loss
was 0.882 s on `paths/213`. HTTP improved on 728 and slowed on 483.
The total HTTP time increased by 2.651 s even as all three quantiles
fell. The largest HTTP regression, `c2rpqs/320`, went from 12.529 to
41.165 s. On IDs the same query moved from timeout to a 43.235 s
answer. Including this new answer changes the integrated ID p99 to
3,764.309 ms across all 1,214 completions. The largest shared HTTP
loss lies outside the earlier active set and warrants a paired rerun.

Both surfaces gained `c2rpqs/273`, `paths/201`, `c2rpqs/6` and
`c2rpqs/152` from the memory-limit category. All four and `c2rpqs/320`
were outside the ten cases with earlier observed dispatch. Logging was
off here, so this earlier set is a sensitivity analysis. On its nine
shared typed answers all nine clocks improved on each interface.
The totals fell from 47.200 to 8.022 s on IDs and from 45.629 to 7.843 s
on HTTP. The tenth case, `c2rpqs/143`, changed from timeout to row or
byte cap and still failed. On IDs `paths/129` changed from timeout to
memory limit. Over all ten attempts the assigned reductions were
97.662 s and 95.848 s respectively. The latter exceeds the full HTTP
reduction of 62.252 s, so the remainder cost more overall.

## Replay

The [checker](../../../docs/vldb/fresh_pair.py) binds the six original
uncompressed receipt digests, one build, ordered nonoverlapping windows,
the earlier dispatch set and the independent answer sources. The
[summary](summary.json) retains losses, changed statuses, counts,
resources and complete delta digests. For individual cases the compressed
receipts store each status or typed bag key and the corresponding clock
pair. A missing typed clock is never imputed as zero.

```sh
python3 -B -m unittest docs.vldb.test_fresh_pair
python3 -B -m docs.vldb.fresh_pair | cmp - bench/results/crj-fresh1/summary.json
```
