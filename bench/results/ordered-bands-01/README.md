# Can we order a reachability join one tied prefix at a time?

A join may have to sort by an unprojected field. Even one inversion among thousands of
witnesses can make a shortcut return rows in the wrong order. This study tests a way to
handle a tie locally. Keep the leading sort key fixed, split that group into ordered
buckets, and finish it before starting the next group.

**In embedded Rust the choice of outer sort changed the result.** On two crossing
requests, comparison sorting plus buckets took 2.14–3.71% longer than direct weighted
packing. On the four requests eligible for a dense histogram, stable scatter cut time
by 6.60–8.27% relative to comparison sorting and by 3.76–5.48% relative to weighted
packing. HTTP effects were smaller or sensitive to which copy of the control ran.

The experiment reused twelve development queries on a synthetic graph of 73,976 triples.
All 240 diagnostic calls and 14,400 timed calls matched ordered response commitments.
There were no missing calls or timeouts. A separate [W3C run](measurements/w3c.tsv)
failed `cast/cast-decimal` in all five configurations, each passing 352 of 353 cases.

## What ran

One executable build supported all five settings. S repeated the same work as T in
a different process. S/T measures variation between nominally identical controls.

| Arm | Procedure |
|---|---|
| T | Pack complete order tuples directly. Use a count for a hit with uniform keys. |
| Z | Try direct ordered output. Recover by packing when the order check declines. |
| B | Comparison-sort the factors. Use stable buckets for tied prefixes. |
| D | Use B with stable outer scatter when its histogram fits. |
| S | Run T again with identical settings. |

The two registered questions have **different denominators and different sets of
queries**. All entries are geometric means of time ratios from the same 60 blocks.
Each observation divides two sums over the specified queries. Below one favors the
numerator. First and repeat use the same process. The OS cache was left intact.

### 1. Does local ordering help on the two crossings?

`stridelate` and `fringelate` each have one strict inversion. The direct route would
misorder visible rows if it dropped the hidden key. The primary comparison is B/T.
The last two columns count B/T block outcomes.

| API and pass | B/T | B/S | B/Z | S/T | Faster | Slower |
|---|---:|---:|---:|---:|---:|---:|
| Rust first | 1.037099 | 1.034777 | 0.926001 | 1.002244 | 16 | 44 |
| Rust repeat | 1.021409 | 1.019714 | 0.912106 | 1.001662 | 22 | 38 |
| HTTP first | 0.990711 | 0.989030 | 0.941494 | 1.001699 | 32 | 28 |
| HTTP repeat | 0.988056 | 0.993249 | 0.936115 | 0.994771 | 27 | 33 |

B beat Z in all four estimates. Comparing only against a policy that checks for crossings
and recovers would hide the Rust regression against T and S. B beat both weighted
processes in just 9 and 10 of the 60 Rust blocks. The small HTTP advantage over T changed
sign in both passes when B ran after T. Omitting a single reversal pair could also
reverse either HTTP comparison with T.

### 2. Does stable outer scatter help where it fits?

Add `strideok` and `fringeok` to the two crossings. The primary comparison is D/B.
The last two columns count D/B block outcomes. D/T and D/S compare the complete strategy
with each copy of weighted packing.

| API and pass | D/B | D/T | D/S | S/T | Faster | Slower |
|---|---:|---:|---:|---:|---:|---:|
| Rust first | 0.934013 | 0.962365 | 0.961080 | 1.001337 | 54 | 6 |
| Rust repeat | 0.917282 | 0.945177 | 0.935589 | 1.010249 | 59 | 1 |
| HTTP first | 0.971446 | 0.955536 | 0.974588 | 0.980451 | 33 | 27 |
| HTTP repeat | 0.991209 | 0.944935 | 0.978644 | 0.965555 | 35 | 25 |

D beat both T and S in 44 and 59 Rust blocks and 27 blocks in each HTTP pass. On the
same four requests B/T was **1.030355 and 1.030411 in Rust**. All four individual Rust
queries favored D over B, T and S in each pass. This also held on the two crossings
alone, which keeps the first question's requests fixed.

The HTTP result deserves caution. On the first pass B/T was 0.983623 while B/S was
1.003235. On repeat, D/B was 0.979307 when D launched earlier and 1.003255 when it
launched later. D/B stayed below one when any single reversal pair was omitted.
D had a higher repeat p99 than B at 6.757 versus 5.620 ms. On
`fringelate` alone, repeat D/T and D/S rose to 1.001775 and 1.003482.

### How much can the second control change the answer?

As a separate [sensitivity check](TABLES.md#paired-sham-sensitivity), we kept each
forward and reversed block together. We recalculated the denominator for each possible
assignment of 15 pairs to T and 15 to S that also meets the specified launch and API
balance rules. The 1,180,980 assignments give **bounds on the recorded clocks**.
They provide no confidence interval.

| API and pass | B over a balanced weighted control, two crossings | D over a balanced weighted control, four requests |
|---|---:|---:|
| Rust first | 1.021354–1.050729 | 0.949255–0.974354 |
| Rust repeat | 1.008552–1.032712 | 0.931871–0.948947 |
| HTTP first | 0.941405–1.040830 | 0.928135–1.003361 |
| HTTP repeat | 0.946658–1.036685 | 0.926570–0.998040 |

Both Rust conclusions survive this stress test. Three of the four HTTP ranges span one.
The remaining upper bound is close to parity. D/B itself does not use a weighted
denominator. Its observed advantage in a reversal pair exceeded the magnitude of the
paired sham difference in 22 and 29 of the 30 Rust pairs, versus 10 and 12 HTTP pairs.

## Where the result stops

* D reported nonzero bins in 16 diagnostic responses and comparison sorting in 28.
  Four responses exceeded the inner capacity and used weighted recovery. These traces
  came from separate processes. Timing enabled no traces, so per-call routing remains
  unknown. The independent model predicts no direct emission by B or D here.
* On `tightwide`, all four experimental paths T, Z, B and D reported packing. Rust D/T
  still rose to 1.013178 and 1.015932. On the six secondary queries D never used a
  histogram in diagnostics. Yet repeat HTTP D/B reached 0.938373. A large difference on
  this control cannot be credited to scatter.
* Results vary by query even on Rust. Repeat D/T was 1.136174 on `foldok` and 0.832064
  on `denseok`. The latter has many more repeated projections. No prevalence estimate
  follows from this sample.
* The median process peak for D was 19.42 MiB on Rust and 18.45 MiB on HTTP. Matched
  D/B peak ratios were 1.004649 and 1.007257. The corresponding wall time ratios were
  0.993443 and 1.005932. Each process covered both cohorts and passes.
* Two other processes showed high CPU usage at both measurement boundaries. Every
  delay remains, including a 31.702 ms Rust Z call on `denseok` and a 28.050 ms HTTP
  Z call on `singleok`. The measurements come from one macOS boot.

The next test should vary rank cardinality and outer occurrences independently near the
histogram cutoff and repeat on unseen workloads. The current rule bounds workspace.
This study does not show that its threshold predicts a speedup. Keep the options
experimental.

## Reproduce the checks offline

Run from this directory with Python 3.12 or 3.14 and the standard library. The
[prior guarded packet](../ordered-groups-05/guarded/source/README.md) supplies the
unchanged requests and ordered commitments. The [source verifier](source/verify.py)
checks the measured revision, graph and oracle. The [measurement rules](METHOD.md)
explain all denominators, instrumentation and omissions.

```sh
python3.12 -IBS -Werror source/verify.py --measurements measurements --historical
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tables.py --check
```

The [complete tables](TABLES.md) include every request, both cohorts, ten contrasts,
launch sensitivity, interactions, throughput, tails and whole-process measurements.
To inspect exact times and calculations, export to fresh directories.

```sh
RUN="$(mktemp -d)"
python3.12 -IBS -Werror replay.py --out "$RUN/report"
python3.12 -IBS -Werror sensitivity.py --out "$RUN/sensitivity"
```

Replay reproduces the fourteen archived query and analysis tables, the summary and the
empty error list byte for byte. Two process tables retain the performance measurements
and omit process IDs and absolute clock origins. There were 13,397 slower comparisons
and two ties among 28,800 paired requests. Among 21,600 matched set totals, 8,917 were
slower and none tied. One call may participate in multiple contrasts and sets.
