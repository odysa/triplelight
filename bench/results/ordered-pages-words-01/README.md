# Ordered pages from reachability words

**Transferring reachability words lowered the registered query-time estimate in all twelve comparisons** across three page selections, two APIs and two sweeps. The reduction ranged from 4.32% to 11.46%. Deferring the reordering of those words saved substantial work inside one loop, but its incremental effect on query time varied. On repeated HTTP requests in the stress panel it increased time by 3.60%.

This packet covers three separately enrolled panels of five configurations on a fixed local store. It contains 128,000 timed calls, 12,800 diagnostic calls, normalized response receipts and [the complete comparison tables](TABLES.md). The original audit admitted every assigned call with zero wrong answers, timeouts or omissions.

## What changed

A reachability join has a small set of roots and a word of reached roots for each goal. Returning a 32-row ordered page ordinarily requires enough work to establish where those rows fall in the full ordered bag. The experiment tests two separate changes.

* **Word transfer** passes the producer’s final words to the page operator. The operator can skip rebuilding them from individual matched endpoint pairs.
* **Deferred remapping** counts a complete prefix before opening it. Only a prefix intersecting the requested page needs its source bits reordered into output order when the physical orientation permits this. The opposite orientation retains the eager transpose.

| Arm | Configuration |
|---|---|
| A | Ordinary execution on the same candidate build |
| C | Reconstruct positive pairs and clip the ordered output |
| W | Transfer words and remap eagerly |
| D | Transfer words and defer when eligible |
| S | Repeat C under a separate label with the same settings |

### Registered time ratios

Smaller than one favors the numerator. W/C measures the delivery change, D/W the incremental deferral path including its checks and setup, and D/C both changes together. S/C is a sham comparison between identical implementations. Each entry gives equal weight to all 40 actions. See [measurement and verification](METHOD.md) for the exact estimator.

| Panel | API and sweep | W/C | D/W | D/C | S/C sham |
|---|---|---:|---:|---:|---:|
| Random | Rust first | 0.9110 | 0.9500 | 0.8655 | 0.9978 |
| Random | Rust repeat | 0.9093 | 0.9700 | 0.8820 | 1.0344 |
| Random | HTTP first | 0.9568 | 0.9903 | 0.9475 | 1.0296 |
| Random | HTTP repeat | 0.9456 | 1.0039 | 0.9493 | 1.0106 |
| Stress | Rust first | 0.9230 | 0.9904 | 0.9142 | 1.0282 |
| Stress | Rust repeat | 0.9222 | 0.9813 | 0.9050 | 1.0266 |
| Stress | HTTP first | 0.9507 | 1.0053 | 0.9557 | 1.0283 |
| Stress | HTTP repeat | 0.9504 | 1.0360 | 0.9846 | 1.0188 |
| Deep | Rust first | 0.8966 | 1.0016 | 0.8981 | 0.9957 |
| Deep | Rust repeat | 0.8854 | 0.9931 | 0.8793 | 1.0011 |
| Deep | HTTP first | 0.9355 | 0.9938 | 0.9297 | 1.0056 |
| Deep | HTTP repeat | 0.9273 | 0.9907 | 0.9187 | 0.9990 |

Random is the primary panel. It uses two uniformly drawn starts without replacement per action. Stress uses the earliest maximum of an earlier seek operator’s modeled cost. It can miss expensive remaps. Deep uses the last complete page. Keep the panels separate. Four pairs of random pages overlap, and one draw coincides with a deep page.

## Negative results and controls

**Order and drift matter.** W/C ranged from 1.0037 when W ran before C to 0.8269 in the opposite order on the first random Rust sweep. In block 6 the random Rust repeat S/C sham reached 1.4586. Across all twelve cells, choosing C or S separately in every block and omitting any one reversal pair gave a worst W ratio of 0.9829. For D the corresponding maximum was 1.0057 on repeated stress HTTP. Even with no reversal pair omitted, the worst D estimate there reached 1.0006. The original assignments remain in every headline number.

**Mapping savings did not translate proportionally.** On the 39 eligible actions, each API’s diagnostic sweeps mapped the following numbers of set bits. The eager comparison comes from the matched cells of those same calls. The counts exclude propagation, setup, key sorting, validation and transport.

| Panel | Eligible D calls per API | D mapped bits | Eager equivalent | Eager transpose calls |
|---|---:|---:|---:|---:|
| Random | 624 | 41,272 | 2,076,224 | 16 |
| Stress | 312 | 25,824 | 1,038,112 | 8 |
| Deep | 312 | 17,304 | 1,038,112 | 8 |

D/W was higher in four of twelve cells. On the stress HTTP repeat it lost 921 of 1,600 matched calls, with a geometric mean p99 ratio of 1.0839. Even the single transposed action, where both paths use eager reordering, had D/W of 1.1438 in that cell. A timed request has no execution trace. These diagnostic results cannot establish which path ran or whether a cache hit occurred during any timed call.

**Tail conclusions depend on the estimator.** W/C was higher in 13 of 120 matched blocks on the equal-action estimate and in 27 on p99. Two of the twelve D/C geometric p99 ratios exceeded one. For the first stress HTTP sweep the geometric mean of within-block W/C p99 ratios was 0.9828. Pooling each arm’s clocks before taking p99 gave 1.0804. In the first random HTTP sweep the worst individual block W/C p99 reached 1.9136. Both tail summaries, every slower-call denominator and sham controls are retained in [TABLES.md](TABLES.md).

The contrasts against A include the bridge and page clipper together. Their large differences cannot be attributed solely to word transfer. The data support further tests of word transfer. They leave deferral, especially its HTTP tail behavior, unresolved. These measurements cover one local boot and one workload. They establish no cold-cache result, external competitor ranking, billion-triple result or comparison with a separately built main branch. They do not justify enabling either optimization by default.

## Offline replay

Run these commands from the result directory using Python 3.12. The replay uses only the standard library. It checks the measurement manifest, request permutations, per-call receipt links, session counters, all reference estimates, sham limits and ordered loss commitments. No database process or network access is required.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tables.py --check
```

To expand all individual slower calls, matched block ratios, action summaries, reversals and controls, choose a fresh output directory.

```sh
RUN="$(mktemp -d)"
python3.12 -IBS -Werror replay.py --require-source --out "$RUN/expanded"
```

The replay should count 140,800 verified receipt links and 51,250 slower paired observations across 256,000 comparisons. Another 55 comparisons tied exactly. Each successful call can participate in several comparisons. The full loss table includes 211 slower calls against ordinary execution. The raw comparison records are recoverable in `slower_calls.tsv` from the supplied [matched clocks](measurements/timings.tsv).

### Independent answers and page selection

The [source packet](source/README.md) checks the independent reference data. The timing replay compares its answer and selection tables byte for byte whenever the source directory is present. The `--require-source` option makes their presence mandatory.

```sh
python3.12 -IBS -Werror source/verify.py
```

For an independent graph reconstruction, keep the sibling [public generator](../ordered-groups-01/source/README.md) in place. Stage the 24 public lockfiles as that generator describes and set `LOCKS` to their directory. Reuse the fresh `RUN` directory above.

```sh
python3.12 -IBS -Werror ../ordered-groups-01/source/generate.py build "$LOCKS" "$RUN/review"
python3.12 -IBS -Werror source/verify.py --graph "$RUN/review/inputs/work.nt" \
  --repository "$(git rev-parse --show-toplevel)" --output "$RUN/words"
```

This release reproduces the historical measurements from the recorded clocks and validates answer commitments. It contains no experimental engine binary. A new execution-time experiment requires the matching implementation, instrumentation and a fresh registration.
