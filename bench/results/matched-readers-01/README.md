# Matched reader and predicate-body clocks

These two experiments use different controls, workloads, denominators and estimators. Each row compares arms inside the same experiment, case and six blocks. A ratio below one favors the candidate. Signed differences are candidate minus control. There is no combined speedup.

* **A119** passed the registered gate for further testing. The candidate reduced time on the targeted object seeks. The original intersection requests missed an important weakness. On additional POS pressure cases, its time was about ten times Auto's.
* **B126** made the query mixture faster in every measured block of the three primary cases against both controls. Construction and the measured pipeline became slower in every one of those comparisons. Changing the control reverses the checked-open conclusion.

Neither experiment supports a default change. Both use warm native operators on sorted identifiers. They do not estimate full RDF ingestion, SPARQL execution, HTTP performance, concurrent throughput or cache-cold service.

## Reproduce the comparisons

Verify the package manifest against an independently retained digest before running the scripts. Python 3.11 or later and its standard library suffice. The public data index SHA-256 is `9feaceb5864878a4f194c0232521db1b910ed9033f5885f7085bdbe55cbd294f`.

```sh
shasum -a 256 -c SHA256SUMS
python3 -IB -W error replay.py verify
python3 -IB -W error test_replay.py -v
python3 -IB -W error test_views.py -v
python3 -IB replay.py A119 --view controls
python3 -IB replay.py B126 --view support
```

The [protocol and data reference](PROTOCOL.md) explains the assignments, checks, exclusions and every output view. Replay requires no engine. It recomputes all 2,496 A119 contrasts and all 550 B126 contrasts from the recorded intervals. Private preparation and capture receipts were verified before export. Public replay can validate arithmetic and assignment consistency. It cannot independently establish graph or operand identity, re-execute the queries or prove answer correctness from the projections.

## A119 reader comparison

Compact and expanded are overlapping YAGO projections with 299,694 and 1,001,790 ranked triples. The candidate, A118 with mask 15, and the A117 control read identical serialized images. Both use the same lifted intersection configuration. The comparison includes specialization and code layout. Auto is a different algorithm with its own representation and construction policy. Timing A118 versus Auto cannot isolate the mask.

Ratios are geometric means of the six matched candidate/control time ratios. Actual seeks cover 160 unbound object floors at anchors or adjacent values. All seeks in the next column add 160 edge probes on the same axis. Mixed is a pass through the registered 5,136 requests. Joins measures its 576 intersections separately. Pressure has 24 additional directed intersections outside that workload. Build starts with sorted identifiers and includes persistence.

| Projection | Control | Actual seeks | All object seeks | Mixed | Joins | Pressure | POS pressure | PSO pressure | Build |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| compact | A117 | 0.3979 | 0.3909 | 0.9702 | 0.9990 | 1.0038 | 1.0039 | 0.9992 | 0.9866 |
| compact | Auto | 0.7269 | 0.6520 | 0.5750 | 0.7101 | 7.5057 | 10.0834 | 0.4798 | 0.2754 |
| expanded | A117 | 0.3082 | 0.3098 | 0.9840 | 1.0049 | 0.9957 | 0.9954 | 1.0104 | 0.9877 |
| expanded | Auto | 0.5993 | 0.5365 | 0.6718 | 0.8507 | 6.9587 | 9.5217 | 0.4860 | 0.2528 |

A118 won both target groups in all six blocks on both projections against A117. The smaller effect on the mixed pass matters for deployment. Read [all headline contrasts](tables/A119-overview.tsv) for scan, count, open, reconstruction and process costs.

### Pressure cases and adverse tails

All 72 compact and 56 expanded positive intersections in the original workload came from identical operands or free-predicate pairs. A separate pre-timing selection added a hit and an empty intersection for each combination of order (PSO or POS) and class (same predicate, different predicate or skewed), in both directions. POS fixes predicate and object. PSO fixes predicate and subject.

A118 lost all 12 POS pressure cells per projection to Auto by geometric mean. The largest single-cell mean ratio was 14.5555 on compact and 13.5986 on expanded. The PSO group favored A118. The smaller operand had 349–1,536 entries for the selected POS cases, compared with 7–144 for compact PSO and 7–422 for expanded PSO. These choices confound order and degree. See [the 144 pressure contrasts](tables/A119-pressure.tsv), including all A117 versus Auto comparisons.

Five A118 versus A117 cells had at least one block over 1.5. None exceeded that threshold in geometric mean. The gate considers nonpressure cell means. It leaves these individual adverse blocks visible.

| Projection | Cell | Mean ratio | Worst block | Wins of six |
| --- | --- | ---: | ---: | ---: |
| compact | `join/spo/2/spo` | 1.0850 | 1.5896 | 1 |
| compact | `pressure_cross_zero_r/pso/2/pso` | 1.1227 | 2.1704 | 2 |
| compact | `scan/pso/2/-` | 1.1945 | 2.8608 | 3 |
| expanded | `count/ops/0/-` | 1.0687 | 1.5513 | 3 |
| expanded | `pressure_cross_zero_f/pso/2/pso` | 1.0641 | 2.5857 | 1 |

The two Auto comparisons contribute another 143 flagged rows. Run `python3 -IB replay.py A119 --view tails` for all 148. These are batch ratios, with no per-call percentile interpretation.

## B126 predicate-body comparison

The trial arm builds a candidate functional predicate body directly from the same sorted slice as the role and flip controls. Role retains forward navigation, flip retains inverse navigation. The candidate pays its admission work and any fallback. Blocks compare the same two operands. An independently built companion is charged once outside repeated phases. The donor experiment below has a different construction path.

The three primary cases have 173,776, 123,500 and 123,500 target edges. LUBM A and B exchange the roles of overlapping operands. Including the fixed companion, the candidate saved 27,696, 1,783 and 1,593 bytes versus role in these cases. These are component differences. Full-store credit, retained boundaries, other indexes and integration costs remain unmeasured.

Here the estimator is the median of six paired ratios. Construction includes encoding and a synchronized file write. Checked open includes reading and validation. The Queries column totals all 16 kernels. Pipeline adds construction, checked open, all queries and release. The last column gives the signed **sum** of pipeline differences over six blocks in nanoseconds. Frame PSO is one kernel within Queries.

| Primary case | Control | Construction | Checked open | Queries | Pipeline | Frame PSO | Pipeline delta ns |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bsbm-primary | role | 1.6957 | 2.0335 | 0.8946 | 1.7219 | 2.2216 | 169698592 |
| bsbm-primary | flip | 1.7009 | 0.8821 | 0.9733 | 1.1153 | 0.5216 | 43762009 |
| lubm-a | role | 1.8328 | 2.0915 | 0.9637 | 1.8156 | 2.2259 | 139542624 |
| lubm-a | flip | 1.8273 | 0.9320 | 0.9723 | 1.1871 | 0.5719 | 50583128 |
| lubm-b | role | 1.8248 | 2.1016 | 0.9632 | 1.8070 | 2.2150 | 139859917 |
| lubm-b | flip | 1.8116 | 0.9283 | 0.9627 | 1.1791 | 0.5681 | 49523167 |

Each primary contrast has eight of sixteen kernel medians above one even though its overall query mixture improved. Every primary checked-open block lost against role and won against flip. Frame PSO also changes sign with the control. The paired median and the ratio of summed costs can disagree even with the same control. For example, BSBM primary release against role has a paired median ratio of 0.816 and a total ratio of 1.372. [All phase summaries](tables/B126-overview.tsv) preserve the six block ratios and signed differences.

### Separate B126 controls

The BSBM companion cases reuse the primary target with specially selected partners. The four generated cases exercise fallback and admission. The last two rows use sparse borrowing on overlapping YAGO views with 1,833 target and 1,867 donor edges each. Both bodies are charged in each arm. These views have no direct timing correspondence to the A119 rows above.

| Case | Decision | Bytes vs role | Queries vs role | Queries vs flip | Pipeline vs role | Pipeline vs flip |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| bsbm-fr | ok | -27696 | 0.9140 | 0.9596 | 1.5634 | 1.0923 |
| bsbm-ff | ok | -27696 | 0.9300 | 0.9545 | 1.7118 | 1.1072 |
| identity | identity | 0 | 1.0262 | 0.9937 | 1.0426 | 1.0001 |
| price | price | 0 | 0.9925 | 0.9742 | 1.0077 | 0.8705 |
| collision | collision | 0 | 1.0007 | 0.9485 | 1.0694 | 0.9024 |
| admitted | ok | -1263 | 0.9109 | 0.8832 | 1.2830 | 1.0341 |
| compact | ok | -2025 | 0.9445 | 0.9383 | 1.0335 | 1.0180 |
| expanded | ok | -2025 | 0.9641 | 0.9642 | 1.0327 | 0.9993 |

### Sensitivity to empty intersections

In the primary cases only the RR orientation has hits. The two additional BSBM partners exercise FR and FF. Each kernel is one measured batch, including both hits and misses when present. The [post hoc support check](tables/B126-support.tsv) partitions entire intersection kernels using the recorded answer counts. It retains every original comparison and does not estimate hit-only latency.

* Against flip, the trial's paired ratios on the two RR kernels with hits were 1.026, 1.023 and 1.010 for BSBM primary, LUBM A and LUBM B. The larger 16-kernel mixture improved against flip in all three cases.
* Against role, the BSBM FR mixture saved 7,949,209 ns over six blocks. Its six all-empty intersection kernels saved 8,370,371 ns. The other ten kernels together **cost an extra 421,162 ns**. Their median paired ratio was 1.010. This sensitivity calculation does not replace the original 16-kernel denominator.

The small number of matched blocks, repeated requests, reused inputs, warm caches and uncontrolled history across triples preclude a population confidence claim. The cost reversals warrant testing on new, independently selected inputs.
