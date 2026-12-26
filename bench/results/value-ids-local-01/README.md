# Value-ID release comparisons on eight local workloads

These are historical measurements of five **experimental** revisions.
No revision here qualifies for a default change. The releases have since
failed additional aggregate-order challenges outside these workloads.

[Reproduction commands](../../vldb/value_study/README.md) cover the driver
and the [eight fixed inputs](../../vldb/value_study/SOURCES.md). All 47
archives use one 10-core Apple M1 Max with 64 GiB RAM on one macOS boot.
The baseline is `e7110ab72`. Each timing comparison uses fresh builds,
then reverses arm order on the second start. The candidate verifier also
checks stores written by the baseline. Four build threads, 4,096 MiB
build memory, a 6,144 MiB read cache and four base orders were requested.

## Replay the complete ledger

```sh
b=bench/vldb/value_study
r=bench/results/value-ids-local-01
python3 -B -W error -m unittest discover -s "$b"
python3 -B "$b/report.py" "$r" --eight value --eight source-check --eight source --eight repaired --eight final
```

[The manifest](campaign.json) pins each compressed receipt, scheduled
configuration and outcome totals. It keeps each pilot and failed attempt
separate. The replay binds the query and Jena answer signatures, checks
the lifecycle of each arm, then compares four regenerated tables with
their committed bytes. It does not rebuild graph data or regenerate
independent answers from digests.

| Panel | Candidate | Verified calls | Wrong | Blocked | Scheduled |
| --- | --- | ---: | ---: | ---: | ---: |
| generator-check | d69e70cc5 | 1,332 | 0 | 0 | 1,332 |
| pairs-check | d69e70cc5 | 24 | 0 | 0 | 24 |
| value | d69e70cc5 | 10,044 | 144 | 0 | 10,188 |
| missing-http | 78da18e4b | 48 | 0 | 24 | 72 |
| source-check | 78da18e4b | 1,008 | 0 | 0 | 1,008 |
| source | 4632f179c | 6,192 | 72 | 0 | 6,264 |
| repaired | 15effd763 | 6,192 | 72 | 0 | 6,264 |
| final | 8e9283fdc | 6,192 | 72 | 0 | 6,264 |
| Total | | 31,032 | 360 | 24 | 31,416 |

All 202 builds and image verifications completed. No OOM, timeout, other
error, missing reference or unverified response occurred. A pilot lacked
the HTTP feature. All strict disagreements in this ledger are synthetic
BI Q4 on 101,277,080 triples. Changing the order of rounded additions
changes the top ten. The [arithmetic diagnostic](../../vldb/value_study/float_audit.py)
can reproduce the disagreement without revising any score. In the
`repaired` panel the baseline and the stratified inline arm each missed
36 calls. Plain matched 108/108. Stratified source matched 3,024/3,024.

## One counterbalanced comparison

Below, `repaired` names the historical registration for `15effd763`.
It combines canonical value IDs, source-order metadata and stratified
packing. The earlier `value` panel includes separate layout and inline
controls. A combined gain cannot be attributed to any one of the three.

Storage includes base and side files observed by the native owned-row
reader, per distinct triple. Rate is distinct triples divided by median
build time. Each time ratio is warm candidate sum divided by warm baseline
sum on fully verified pairs **within one interface**. Lower is faster.
The two synthetic BI sizes and the captured BSBM sizes are different inputs.

| Input | Store bytes/triple, base → source | M triples/s, base → source | HTTP | Rust IDs | Rust owned |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic BI 9.21M | 13.355 → 9.708 | 4.332 → 4.409 | 0.989 | 0.960 | 0.975 |
| Synthetic BI 101.28M | 14.313 → 10.799 | 2.654 → 2.558 | 0.846 | 0.916 | 0.970 |
| BSBM 10.10M | 35.398 → 29.593 | 2.353 → 2.205 | 0.860 | 0.696 | 0.706 |
| BSBM 100.00M | 36.220 → 29.839 | 1.679 → 1.645 | 0.868 | 0.792 | 0.787 |
| LUBM 13.41M | 14.512 → 9.152 | 3.670 → 3.940 | 0.954 | 1.035 | 1.056 |
| WatDiv 10.91M | 19.241 → 16.540 | 4.029 → 3.966 | 0.975 | 0.906 | 0.990 |
| Generated LUBM 9.72M | 14.716 → 9.576 | 3.405 → 3.154 | 1.094 | 1.100 | 1.006 |
| Generated WatDiv 4.29M | 12.062 → 9.940 | 4.017 → 3.874 | 0.964 | 1.031 | 1.286 |

* [Lifecycle](lifecycle.tsv) includes base-only bytes, build peaks, sampled
  scratch and startup. Do not sum a build once per reader. Samples can miss
  short peaks. HTTP RSS is sampled. Embedded RSS uses the child high-water
  mark. WatDiv 10.91M adds about 3.87 bytes per triple in side files.
* [Latency](latency.tsv) reports throughput and p50, p95 and p99 by arm and
  interface. Each timing query has six calls per start. The first call
  follows process startup, with no OS eviction guarantee. The second is
  warmup. Both count for correctness. The remaining four are warm.
* [Aligned](aligned.tsv) shows the common verified support and the effect
  of duplicate query texts. The captured LUBM suite has 14 entries but
  12 distinct texts. Q4 on the largest synthetic BI point fails on the
  baseline and contributes no matched time.
* [Per query](per_query.tsv) includes all regressions. Of 252 query and
  interface pairs, 249 had comparable warm medians, 95 were slower on the
  candidate and 45 were slower in both starts and overall. None of these
  pooled median ratios exceeded 1.5. Per-call tails are a different metric.
  These two starts give descriptive comparisons only.

## Final V10 comparison

The `final` panel uses the same definitions and the same fixed workload
identities as `repaired`. Its 36 fresh builds and 6,264 scheduled calls
include the same 72 strict disagreements. Stratified source passed all
3,024 scheduled calls. The eight-workload result does not resolve the
[separate fold failures](../value-folds-local-01/README.md).

| Input | Store bytes/triple, base → source | M triples/s, base → source | HTTP | Rust IDs | Rust owned |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic BI 9.21M | 13.355 → 9.708 | 4.484 → 4.505 | 0.999 | 0.961 | 1.007 |
| Synthetic BI 101.28M | 14.313 → 10.799 | 2.744 → 2.615 | 0.985 | 1.116 | 1.125 |
| BSBM 10.10M | 35.398 → 29.593 | 2.381 → 2.331 | 0.849 | 0.693 | 0.716 |
| BSBM 100.00M | 36.220 → 29.839 | 1.624 → 1.599 | 0.929 | 0.792 | 0.790 |
| LUBM 13.41M | 14.512 → 9.152 | 3.356 → 3.407 | 0.995 | 1.040 | 0.980 |
| WatDiv 10.91M | 19.241 → 16.540 | 4.020 → 3.732 | 1.005 | 0.901 | 1.029 |
| Generated LUBM 9.72M | 14.716 → 9.576 | 3.413 → 3.152 | 0.937 | 1.160 | 1.157 |
| Generated WatDiv 4.29M | 12.062 → 9.940 | 3.986 → 3.885 | 1.101 | 0.975 | 1.010 |

The smaller stores recur across revisions. The new source reader has
the same observed sizes as the previous one. Of 252 query and interface
pairs, 249 had comparable warm medians. The candidate was slower on 110
and slower in both starts and overall on 52. None had a pooled median
ratio above 1.5. The slowdown on the largest synthetic BI point includes
Q3 in both Rust readers. The small aggregate HTTP improvement on captured
LUBM reverses when each distinct query text receives equal weight.
