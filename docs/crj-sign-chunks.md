# Reading only one sign's weights

The [first sign index](crj-sign-index.md) can eliminate repeated
verdict lookups. On nine planted shapes, full bitmap replay still
inspected 9,220 weights. A smaller number of marked rows can also
require many more label-head reads. This experiment addresses both
costs by changing where each completed bitmap word lives.

## Representation

```text
Before
   label verdicts -> weight scan -> mark occurrences -> swap and truncate

   target high   [ sign words ][ ... ][ row masks ]
   target low    [         occurrence heads       ]

After
   label verdicts -> save signs and count both classes
                                  |
                              read fewer weights
                                  |
                       choose sign by head and row cost
                                  |
                         mark -> swap or retain

   target high   [ row mask ][ 30 other rows ][ sign word ]  per full chunk
   target low    [            occurrence heads             ]
                32c                                      32c+31
```

There are `N` mappings in the input bag, `D≤N` distinct endpoint
pairs, `C=ceil(N/32)` chunks of rows and `W=floor(D/32)` complete
chunks of labels. Positive labels denote accepted pairs. Marking
negative labels simply inverts the final row masks.

In the [row implementation](../crates/triplelight-exec/src/path/crj/rows/slot.rs),
the target at row `d` contains the head of label `d` in the low 32
bits and its exact occurrence count in the high 32 bits. Links between
occurrences use the source cell. Every complete group of 32 labels
writes its signs into the high word of the group's **last** label.
The old cell must be read to preserve the head. At exactly this point
both that head's weight and its sign are available. We count this
weight toward its sign's mass before overwriting it. The other
weights remain readable. A scalar holds any partial final sign word.

The high word of row `32c` becomes the acceptance mask for rows in
chunk `c` only **after** the weight phase ends. These slots and the
full-group sign words are disjoint. A one-row final chunk has no
complete group of labels to store. Every occurrence pointer is intact,
including the heads whose counts were replaced. No external row or
label buffer is allocated.

The weighted scan checks all `D` verdicts before commitment. Failure
to allocate during grouping or traversal, a missing proof or an
interrupt before commitment restores the original two endpoints from
the stable directory. The optional `retain_mut` variant can read a
chunk's mask from its first row before modifying or dropping that row.
After the last precommit cancellation check it takes ownership of the
vector and publishes it back only when complete. A later interruption
aborts the query and drops the private vector. There is no fallback
to the original input after this transfer. This does not rely on
the standard library's internal layout while unwinding. The tests
interrupt on both sides of the ownership transfer.

## Work model and decision rule

For each sign `s` write `J_s` for its number of labels and `M_s`
for its number of occurrences. Let `a_s` be the number of labels of
that sign whose weights were observed while writing a complete word.
Thus `a₊+a₋=W`. Once the signs are known, the smaller unweighed class
contains

$$
U = \min(J_+ - a_+, J_- - a_-)
$$

labels. Read just these `U` weights by enumerating the signs in the
bitmap and excluding every full chunk's final bit. We inspect positives
when the two unweighed counts tie. The opposite mass follows by
subtraction from `N`. The [decision code](../crates/triplelight-exec/src/path/crj/rows/slot/weights.rs)
can minimize marked occurrences or minimize

$$
S_s = J_s + 3M_s.
$$

This is the same unit model as the [sign-index comparison](crj-sign-index.md).
Each selected label needs one head load. Each occurrence reads its
previous link and reads and writes a row-mask cell. Ties mark positives.
For example, take one positive label of weight 2,048 and 2,047 negative
singletons. Minimizing occurrences marks negatives. Marking positives
adds one occurrence but saves 2,046 head reads, reducing the modeled
cost by 2,043.

### A bound against both direct scans

The comparator is the cheaper of **two specified** scan-and-mark
implementations, each of which reads every verdict and always marks
its assigned sign. The comparator pays no cost to choose between them.
It still must clear its `C` mask cells, preserving their heads. Its
work is

$$
B = D + 2C + \min(S_+, S_-).
$$

The priced algorithm uses the same sign as this comparator. Let `R≤U`
be the actual number of additional weights read and `Y≤W` the number
of complete sign words reread for weighing. The complete weight pass
uses `R=U` and `Y=W`. A completed sign word requires one read and
one write to preserve the old head, then one read during marking.
Hence total work through marking is

$$
A = B + R + 3W + Y.
$$

Both signs have at least `R` labels and at least as many occurrences.
Thus `B≥D+2C+4R`. Also `2R≤D−W`, `D≥32W` and `C≥W`. Combining,

$$
12R + 256W \le 6D + 250W \le 13D + 26C.
$$

It follows that `64(R+4W)≤13B`, giving **`A≤(77/64)B`**.

This ratio is tight for the complete weight pass. For each of `m`
groups of 64 unit weights, assign positive signs to offsets 0 through
29 and 62, and negative signs elsewhere. Both terminal bits are
negative. Then `D=N=64m`, `W=C=2m` and `U=31m`. There are `31m`
positives and `33m` negatives. The comparator pays `192m` and the
additional work is `39m`, exactly the stated ratio.

### Stop when spare weight can no longer change the decision

Let `L_s` include the mass of weighed labels of sign `s` plus one per
remaining label of that sign. Write `E=N−L₊−L₋` for unassigned mass.
If only one sign has unweighed labels, it receives all of `E`.
Otherwise the worst completion for a candidate sign assigns all
remaining mass to it. The positive side is safe exactly when

$$
J_+ + 3(L_+ + E) \le J_- + 3L_- .
$$

The negative test reverses the signs and uses a strict inequality.
When both tests fail, the two extreme completions select different
sides, so no universally valid decision is possible from the observed
weights alone. The certified rule tries this test before the weight
pass and after each newly revealed weight. It preserves the exact
comparator sign. No probability model of reachability is required.
If it stops early the diagnostic reports lower bounds explicitly.

A sharper worst-case bound follows. If there is no weight pass, the
extra work is just `3W`. Otherwise let `J` denote the number of labels
on the finally selected side. The first test could not decide. Thus
even giving that side all excess above unit weights must allow its
cost to reach the opposite side's minimum cost,

$$
4J + 3(N-D) \ge 4(D-J).
$$

Since `2C≥N/16` and `J≥R`,

$$
B \ge D + N/16 + 4J \ge 55D/48 + 23R/6 .
$$

For nonempty input the fraction
`(R+4W)/(55D/48+23R/6)` is increasing in `R` for `W≤D/32`.
Substituting `R=(D−W)/2` gives `24(D+7W)/(147D−92W)`,
increasing up to `234/1153` when `W=D/32`. Consequently the
certified cost is **at most `(1387/1153)B`**. Empty input costs zero.

For the limiting family, take the previous 64-label groups and add
`floor(8m/3)+1` extra occurrences to label 32, an unweighed negative.
Both decisions remain possible until the final positive singleton
is checked. That singleton is in the last complete group. Thus
`R=31m` and `Y=2m`. The additional work stays `39m` and
`B/m` tends to `1153/6`. The ratio approaches the sharper bound.

The [independent model](../bench/vldb/crj/postings/chunk_model.py)
enumerates feasible positive masses on small instances and checks
both extreme completions on larger ones. The
[published checks](../bench/results/crj-posting-oracle/sign-chunks/model.json)
cover all 59,048 signed compositions through ten rows, 6,912 separate
boundary checks and 16 witnesses. Pricing changes the sign on 2,610
small compositions. Certification reduces logical work on 28,754.
These counts do not estimate real workload frequencies.

### How many weights must an adaptive policy inspect?

Consider the state immediately after the completed sign words have
been saved. Grant the algorithm all signs, all anchor weights and
the total row count. Each additional probe reveals the exact
multiplicity of one chosen unmeasured label. Hidden multiplicities
are positive integers with the specified total. The algorithm must
return the cheaper sign exactly, including the positive tie rule.

If the completion test succeeds, no further probe is necessary.
Otherwise the deterministic minimax number of remaining probes is
**exactly `U`**, even if the algorithm chooses its next label after
seeing every previous result. The upper bound follows by inspecting
the smaller pending class. For the lower bound, the adversary answers
one on each probe. This leaves both lower masses and the excess
unchanged. As long as both classes have unmeasured labels, the entire
excess can still be assigned to one such label of either class.
Those completions require different decisions. No order can exhaust
a class in fewer than `U` probes. At exhaustion the adversary can
complete the input by assigning the remaining excess to the other
class. The argument applies again at every intermediate observation.

The [independent game tree](../bench/vldb/crj/postings/chunk_game.py)
evaluates both possible next signs and every feasible excess assigned
to the probed label. A state records the two pending counts, excess
and the signed gap between the lower scores. The
[finite check](../bench/results/crj-posting-oracle/sign-chunks/game.json)
covers 35,178 integer states with at most ten pending labels and
twelve excess occurrences. It finds 21,060 ambiguous states.
The probe claim is conditional on this information model. In
particular, it does not cover a representation that can read a
multi-label sum as one operation.

### Width and an asymptotic lower bound

For a hypothetical sign word of `b≥16` bits, set
`W=floor(D/b)` and `C=ceil(N/b)`. Assume the endpoint still has room
for the whole head in addition to the sign word. Only `b=32` is
implemented. At a fixed `D,W` the ratio
`(R+4W)/(D+2D/b+4R)` increases with `R` since `D+2D/b−16W>0`.
Substitute `R=(D−W)/2`. The numerator increases with `W` and the
denominator decreases. Taking `W=D/b` gives

$$
A/B \le 1+\frac{b+7}{6b} = \frac{7(b+1)}{6b}.
$$

For the certified pass, substitute the lower bound
`B≥(1+14/(3b))D+(4−16/(3b))R` when the initial decision is
unresolved. This follows from the same necessary excess condition.
The ratio again increases with `R` and then `W` since
`1−34/(3b)+64/(3b²)>0` for `b≥16`. The resulting bound is
`1+3b(b+7)/(18b²+16)`. The immediate stop costs only `3W` extra.
The [width checks](../bench/results/crj-posting-oracle/sign-chunks/game.json)
use exact rational arithmetic for six widths and every label count
through 256.

For a lower bound on the **two-phase** contract, fix `D=2bm`,
`N=D+1`, balance signs among anchors and also among all remaining
labels, and give every anchor unit weight. Place the sole extra
occurrence on an initially unknown label. Either side can be cheaper.
The adversary above forces at least `(b−1)m` probes. Whichever sign
wins, the direct comparator cost is `(6b+4)m+2`. If each decision
probe is charged separately from the later mandatory scan-and-mark
operands, the worst ratio is at least

$$
1 + \frac{(b-1)m}{(6b+4)m+2}.
$$

The upper and lower bounds both approach `7/6` as the word width
grows. This leaves a finite-width gap. At 32 bits the limiting
probe-only lower bound is `227/196` as `m` grows. An implementation
that reuses decision reads as later head loads, or directly stores
the output mask during weighing, is outside this additive lower bound.

### Scope

This proof compares the specified logical operand counts. It makes
no statement about hardware instructions, cache misses, elapsed time,
a globally optimal data structure or an unrestricted offline algorithm.
Grouping, traversal, allocation and retention are outside the bound.
The row mask placement can change locality. This is independent of
the CRJ reachability bound and its traversal oracle. Reading the
smaller class and inferring a complement are standard techniques. The
specific question here is what can be guaranteed when overwriting
live label heads is forbidden and the weight information is acquired
while reusing the same row cells.

## Independent controls

| `TL_CRJ` | Distinguishing operation |
|---|---|
| `linked4` | Always mark positives |
| `linked-negative4` | Always mark negatives |
| `minority-bitmap4` | Dense bitmap and full positive-weight scan |
| `minority-stride4` | Same scan with signs and row masks at opposite ends of chunks |
| `minority-anchored4` | Read the smaller unweighed class and minimize marked rows |
| `minority-priced4` | Minimize head plus chain accesses |
| `minority-certified4` | Stop once the comparator sign is certain |
| `minority-certified-retain4` | Same certificate, then one stable retention pass |

## Planted cases

The [model](../bench/vldb/crj/postings/chunk_report.py) uses the
signed multiplicities of the [generated endpoint pairs](../bench/vldb/crj/postings/chunk_capture.py)
to predict the selected sign, number of label heads and row links
visited, weight reads and chunks scanned. It never reads a query
trace to determine the winning sign. Each shape contributes once
to these totals. `R` and `Y` exclude the counts obtained as a
by-product of a sign-word write.

| Choice | Extra weight reads | Chunks reread for weights | Marked labels | Marked rows | Logical accesses |
|---|---:|---:|---:|---:|---:|
| Positive | 0 | 0 | 15,236 | 26,836 | 130,837 |
| Negative | 0 | 0 | 16,517 | 26,579 | 131,347 |
| Bitmap | 15,236 | 0 | 15,232 | 18,643 | 124,466 |
| Stride | 15,236 | 0 | 15,232 | 18,643 | 124,466 |
| Anchored | 7,879 | 992 | 15,232 | 18,643 | 118,101 |
| Priced | 7,879 | 992 | 11,140 | 18,644 | 114,012 |
| Certified | 1,989 | 162 | 11,140 | 18,644 | 107,292 |
| Certified with retention | 1,989 | 162 | 11,140 | 18,644 | 107,292 |
| Better fixed sign per shape | 0 | 0 | 11,140 | 18,644 | 102,165 |

The smaller unweighed class saves 7,357 reads but needs 992
additional sign-word accesses. On `clustered`, the new pass costs
64 extra accesses. On `none` it costs 128 extra because it checks
every chunk despite the absence of positive labels. Certification
avoids both regressions. Pricing changes the favored side only
on `head-trade` and `head-tie`. The latter saves 2,046 head loads
without changing the marked mass. The savings from certification
are concentrated in the unit-weight cases. It cannot save a single
probe on `late` or `certificate-bound`. The `full-bound` priced
ratio is `77/64` and the `certificate-bound` certified ratio is
`1233/1025`. The comparator is strictly cheaper on these cases.

## Execution checks and shared-host diagnostics

The [planted ledger](../bench/results/crj-posting-oracle/sign-chunks/runs.jsonl)
contains 1,768 successful embedded requests. Each of 104 shape
and arm combinations has one separate order audit and 16 diagnostic
repetitions across cyclic and reversed worker orders. Every typed
bag matches its generated reference. Traversal counters, serialized
row order and both peak reservation counters agree across arms for
each shape. The audits independently compare the ordered digest
of demands, events and proofs across the arms. All projected replay
counts agree with the model.

The [diagnostic summary](../bench/results/crj-posting-oracle/sign-chunks/report.json)
records measured clocks separately. Each entry below counts the
shapes on which the second policy has a lower median among its 16
samples. The last column uses the median of the **sum within each
request**. There were no equal medians in these comparisons.

| Comparison | Replay | Retention | Replay plus retention |
|---|---:|---:|---:|
| Bitmap to stride | 5/13 | 3/13 | 3/13 |
| Stride to anchored | 4/13 | 8/13 | 4/13 |
| Anchored to priced | 2/13 | 6/13 | 3/13 |
| Priced to certified | 7/13 | 7/13 | 6/13 |
| Certified to retained | 7/13 | 1/13 | 1/13 |
| Positive to retained | 3/13 | 1/13 | 3/13 |

Retention's median exceeds replay's in 100 of 104 cells. The
attempt to combine mask consumption with `retain_mut` is a
negative result. Its combined median is higher on 12 of 13 shapes
against the otherwise identical certified arm. Only `all` favors
this variant. On `none`, the combined median increases from
67,833.5 ns to 76,230 ns. The opposite outcome on `all` is
38,458.5 ns against 36,437 ns. Per-stage clocks and other activity
on the shared host can matter at these scales. These comparisons
diagnose where to investigate next. They do not justify enabling
a policy, an end-to-end speedup or a hardware-counter claim.

## WDBench replay and the 1 MiB boundary

The [independently referenced ten-query cohort](crj-linked-replay.md)
is a targeted subset of 2,658 queries on the 1,253,567,798-triple
store. It exercises 27,227,058 input mappings and 416,443 labels
summed once per query. Results here are embedded ID diagnostics,
without performance comparisons. Each of eight workers replays the
cohort at 1,024 MiB and repeats `c2rpqs/234`. Three arms also run
`c2rpqs/143` then `c2rpqs/234` at both 729 and 728 MiB.

| Choice | Weight reads | Words reread | Marked labels | Marked rows | Logical accesses |
|---|---:|---:|---:|---:|---:|
| Positive | 0 | 0 | 9,047 | 732,123 | 4,323,563 |
| Negative | 0 | 0 | 407,396 | 26,494,935 | 82,010,348 |
| Bitmap or stride | 9,047 | 0 | 9,005 | 710,935 | 4,308,031 |
| Anchored or priced | 8,720 | 13,009 | 9,005 | 710,935 | 4,320,713 |
| Certified or retained | 8,713 | 12,973 | 9,005 | 710,935 | 4,320,670 |
| Better fixed sign per query | 0 | 0 | 9,005 | 710,935 | 4,259,957 |

Totals exclude repeats and pressure runs. **The new weighing pass
regresses here.** Relative to bitmap, certification avoids 334
weight reads but adds 12,973 sign-word reads. It costs 12,639
more accesses. Pricing changes no chosen sign in this cohort.
Only `c2rpqs/126` favors negative chains. The 21,188 fewer row
visits on that input explain why certification still narrowly
beats the uniform positive policy by 2,893 accesses. This does
not establish a query speedup.

All completed requests match the earlier independent typed bags
and the control's serialized order. `c2rpqs/125` keeps 257 rows
at the measured stage before a separate grounded test reduces the
final answer to 209. We compare to the independent reference for
that prefix as well. Counters match the earlier traversal and
reservation controls and all eight arms agree on the ordered
demand, event and proof digest. Real per-label multiplicities
are private. Aggregate counts suffice to check the selected sign,
head and row counts and the claimed upper bounds. Exact scan
lengths on real queries come from instrumentation, with paired
checks for feasibility. The planted inputs independently predict
the exact lengths.

The [100-request ledger](../bench/results/crj-posting-oracle/sign-chunks/wdbench.jsonl)
retains all three failures. The maximum tracked reservation at
1,024 or 729 MiB is 763,637,432 bytes. At 728 MiB, every tested
arm reaches 759,836,344 bytes on `c2rpqs/143` and refuses another
4,194,304 bytes. The capacity fallback publishes no replay marks.
All three fallback queries time out at the 60-second limit.
The next `c2rpqs/234` request succeeds in each of the same
workers. All 14 sentinels complete. No spill bytes are recorded.
The [recomputed summary](../bench/results/crj-posting-oracle/sign-chunks/wdbench-report.json)
keeps the pressure and repeated requests separate. Reservation
bytes measure the query ledger. They exclude the decoded cache
and other untracked process allocations.

## Reproduction

Use the measured source for both binaries and the integrated checkout
for scripts. Start with a fresh private directory and no inherited
`TL_` or `TRIPLELIGHT_` settings. The embedded ID worker is a release
build with the memory probe available. The query cap is 128 MiB with
spilling on the planted panel. The decoded cache is 1 GiB and Rayon
uses two threads.

```sh
revision=09e1f74169a7336dcb596c1aa1f84b3ec8e14371
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/src" "$revision"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=2 RUST_TEST_THREADS=2
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/src/Cargo.toml"
cargo +1.100.0 build --release --locked --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"
ids="$tmp/target/release/wdbench-ids"
python3 -B -m bench.vldb.crj.postings.chunk_capture \
    "$tmp/target/debug/triplelight" "$ids" "$tmp/planted" \
    --host shared-host --revision "$revision"
python3 -B -m bench.vldb.crj.postings.chunk_report "$tmp/planted/runs.jsonl"
```

For the read-only panel, use the original checkout and manifest-pinned
store referenced by the [linked-replay experiments](crj-linked-replay.md).
Keep the source, worker logs and result bodies private. Only the
projected counters and digests belong in a public receipt.

```sh
python3 -B -m bench.vldb.crj.postings.chunk_dispatch capture \
    "$WDBENCH_SOURCE" "$WDBENCH_STORE" "$ids" "$tmp/wd" --revision "$revision"
python3 -B -m bench.vldb.crj.postings.chunk_dispatch project \
    "$ids" "$tmp/wd" > "$tmp/wdbench.jsonl"
```

Replay the public artifacts without a store.

```sh
root=bench/results/crj-posting-oracle/sign-chunks
python3 -B -m bench.vldb.crj.postings.chunk_game | cmp - "$root/game.json"
python3 -B -m bench.vldb.crj.postings.chunk_model | cmp - "$root/model.json"
python3 -B -m bench.vldb.crj.postings.chunk_report | cmp - "$root/report.json"
python3 -B -m bench.vldb.crj.postings.chunk_dispatch report | cmp - "$root/wdbench-report.json"
python3 -B -m unittest bench.vldb.crj.postings.test_chunk_model \
    bench.vldb.crj.postings.test_chunk_report
```
