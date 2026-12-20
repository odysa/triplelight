# How much of the meeting result survives sensitivity checks?

The [single-boot comparison](crj-corpus-meeting.md) identifies which
requests changed. The [slot-level audit](../bench/results/crj-corpus/influence/meeting.json)
reconciles all 2,658 job slots on each interface, including timeouts
and over-limit responses. The [methods](crj-corpus-influence.md)
give the exact identities, the assumed counterfactuals and proofs of
the bounds. Negative durations favor meeting. A speed ratio above one
favors meeting.

## Account for every second

| Change s | Typed | Same failure | Meter gap | Unpaired wall | Residual | Job |
|---|---:|---:|---:|---:|---:|---:|
| HTTP | -45.728 | -1.242 | -0.004 | -59.167 | -0.859 | -107 |
| Embedded | -67.833 | -172.282 | -42.898 | -66.512 | +2.525 | -347 |

The columns sum to the whole-job change before decimal rounding.
The unpaired column retains complete wall intervals on any status
change and when an inner clock is unavailable. Embedded gaps include
exporting typed bindings. The residual includes supervising workers,
client validation and archive creation. A job difference has up to 2 s
of timestamp uncertainty.

Only 67.833 s of the 347 s embedded reduction came from matched
typed meters. The largest contribution was 172.282 s on failures
that retained the same disposition. Outside the active cohort the
exchange sum fell by 254.621 s, of which only 30.464 s came from
matched typed meters. A change in time spent reaching a memory
limit or a row cap can materially change the headline job time.

### The influence of `c2rpqs/143`

Both HTTP arms failed to supply a complete typed result. A timeout
became a byte-cap abort, cutting 57.162 s from request wall time while
causing one extra restart. Removing its wall contribution alone leaves
49.838 s of the job reduction. If every restart costs the same
nonnegative amount up to 5.332 s and the abort pays for its successor,
removing this slot still leaves a 47.84–57.17 s reduction, including
rounding. Neither calculation simulates later cache state.

The embedded transition from timeout to row cap accounts for
57.438 s. Omitting this slot leaves a 289.562 s job difference
favoring meeting before timestamp uncertainty. The other change
of disposition, from timeout to memory limit on multiple_bgps/273,
accounts for the remaining 9.074 s of unpaired embedded time.
Both embedded jobs ran with a single worker.

### How concentrated are the differences?

Six matched HTTP contributions suffice to erase the typed-clock
reduction. They are `c2rpqs/133`, `/125`, `/132`, `/129`, `/320` and
`/222`. No five suffice. If only one contiguous block can be removed,
the shortest spans 2,224 original positions. Restricting to the
outside cohort, the last two queries alone erase its typed gain.
Among the outside queries with no reads recorded on either side,
87 arbitrary deletions are needed to erase the **loss**.

For embedded Rust the corresponding minima are 18 arbitrary
matched contributions or a contiguous block of 2,264 slots.
Erasing the all-disposition exchange reduction takes at least
172 arbitrary slots or a contiguous block of 2,525. These are
influence calculations over fixed observations. Every slot is
retained in the benchmark.

## Read and worker sensitivity

The nine completed active HTTP queries still save at least 16.963 s
in total even if an adversary discounts any amount of a query clock
when its request recorded reads. This bound concerns only exposure
to reported reads. The outside cohort lost 11.926 s of request wall
on 2,005 slots with no reads recorded in either run. The remaining
643 slots gained 23.311 s. The smallest hypothetical read service
floor preserving a strict aggregate HTTP wall gain is 23,487,853
bytes/s across all slots, and 289,950,678 bytes/s outside the cohort.
These are break-even values under the assumed stall model.

All ten active embedded main requests recorded reads. The nine
matched active meters require a floor of 26,484 bytes/s to retain
a strict aggregate gain under the model. At 10 MiB/s they save
between 36.330 s and 37.646 s. With no floor the interval includes
a loss of 8.558 s. Across all 1,211 matched embedded meters the
break-even floor rises to 46,109,347 bytes/s. Outside the active
cohort, 718 slots with no reads in either run lost 11.493 s of wall
time. Of these 702 also lacked reported memory.max events and
major faults on either side, losing 10.565 s.

For main, 1,255 complete response bodies have equal lengths and
dispositions across the two interfaces, totalling 1,270,359,931 bytes.
The HTTP parser received another 2,275,588,078 bytes in 116 responses
that exceeded the row limit. IDs rejected over-limit row counts
before export. Ignoring the extra client work would risk assigning
the entire residual gap to 531 HTTP restarts.

Meeting had exactly the same body volumes and one extra restart.
Only under the shared-work assumptions in the methods, and if the
extra HTTP validation costs at most as much per byte as the shared
bodies, the estimates are 4.828–5.163 s per restart on main and
4.806–5.148 s on meeting. Allowing four times that cost per byte
lowers the minima to 3.847 s and 3.802 s. With unrestricted other
costs the lower bound is zero. The clocks cannot distinguish
startup, abort cleanup and checking.

## Two checks on common drift

Embedded main, the intervening observer and meeting spent
45.927 s, 47.387 s and 8.558 s on the nine completed active meters.
Meeting beat both earlier clocks on seven, lost to both on /127,
and fell between them on /124. Allowing a separate untreated
reference between the two earlier measurements for each query
gives an aggregate gain of 37.150–39.048 s on the nine. The
smallest multiplicative expansion of that reference interval
that can erase the gain is 5.341. For the 1,202 outside cases
the analogous gain is 2.115–46.133 s, with a break-even factor
of just 1.0083. The observer uses an instrumented build.

The interfaces ran in opposite orders across the two builds. A
reciprocal order effect would cancel in the geometric mean of their
ratios. The final column is the square root of the embedded ratio
divided by the HTTP ratio. An unobserved trend common to both
interfaces does **not** cancel.

| Active slot | Embedded ratio | HTTP ratio | Combined ratio | Order factor |
|---|---:|---:|---:|---:|
| c2rpqs/234 | 33.670 | 19.009 | 25.299 | 1.331 |
| c2rpqs/129 | 8.999 | 8.478 | 8.735 | 1.030 |
| c2rpqs/133 | 12.622 | 12.105 | 12.361 | 1.021 |
| c2rpqs/125 | 8.519 | 7.801 | 8.152 | 1.045 |
| c2rpqs/126 | 1.029 | 1.094 | 1.061 | 0.970 |
| c2rpqs/124 | 0.997 | 1.074 | 1.034 | 0.963 |
| c2rpqs/132 | 10.964 | 10.675 | 10.819 | 1.013 |
| c2rpqs/127 | 0.993 | 1.125 | 1.057 | 0.940 |
| c2rpqs/123 | 1.327 | 1.240 | 1.283 | 1.035 |

Of the 1,202 outside cases, 260 improved on both interfaces and
325 regressed on both. For 493 jointly typed controls without a
static path site, the 95th percentile absolute multiplicative
movement of the combined ratio was 2.492 and the maximum was
7.958. For 323 c2rpqs controls without a site marked both the
figures were 1.849 and 5.565. The same five active queries
(/234, /129, /133, /125 and /132) exceeded both maxima. Only
/234 exceeded the 14.590 maximum across **all** outside cases.
The control movements are empirical sensitivity factors and
cannot certify how much bias affected any specific query.

## Independent checks and replay

The 13 matching Jena gate answers and nine matching HDT answers
are disjoint. Together they check 22 of the 1,211 common typed
cases (1.82%) and 87,783 of the 8,880,047 rows (0.99%). The other
1,189 cases and 8,792,264 rows agree across builds and interfaces
without either independent reference. The size-only embedded
observation on /143 remains outside these counts.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --complete --verify "$b/influence/meeting.json"
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --rows http > meeting-http-slots.tsv
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --rows ids > meeting-ids-slots.tsv
```
