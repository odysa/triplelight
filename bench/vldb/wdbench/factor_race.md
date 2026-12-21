# Interleaving exact OPTIONAL counts

`TL_OPTIONAL_MASS=race` is an opt-in schedule on the
[existing optional star domain](optional_mass.md). The direct and
exception routes can each finish the count independently. A race
requires no prediction of how many roots have nonunit degree.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Compare posting totals] --> B[Run selected route to completion]
    end
    subgraph After
        C[Share mandatory totals and smallest source] --> D[Direct accumulator]
        C --> E[Exception accumulator]
        D --> F[Advance smaller probe tally by one root]
        E --> F
        F -->|unfinished| F
        F -->|first complete| G[Return complete answer and discard other sum]
    end
```

Forced and competing routes use the same resumable state machine.
The mandatory phase visits the same smallest source. Direct includes
the OPTIONAL multiplier immediately. The exception route accumulates
the mandatory sum first, skipping that scan when a single posting
already supplies the sum. It then enumerates repeated optional keys
in the order used by the forced evaluator. At most two backend
cursors are live per component. The two totals and the cursor
positions are constant-size state. Both routes share one charged
descriptor vector. A cursor may have its own storage-layer caches.

With no optional arm the race control runs the direct schedule once.
An empty anchor ends the star at the common prefix. Each completed
route computes the same value by the independent-witness argument.
An interruption or storage failure aborts the query, even during
speculation. A losing sum is never checked as the final answer.
The same checked count arithmetic allows a later zero product
to annul an oversized intermediate.

## Bound in logical probes

A probe is one invocation of snapshot or cursor count or seek by
the operator. This includes terminal seeks and cache hits. It excludes
loop control, cursor creation, dictionary lookup, actions within a
backend method and downstream aggregation. For width m, one advance
takes at most one seek, one source degree count and one count per other
spoke. Its charge is at most m + 1. Transitions that skip a missing
or unary source need no extra probe.

Let D and E be the costs of complete forced direct and forced
exception runs on the same immutable snapshot. Charge their common
mandatory prefix once. Thereafter advance the route with fewer
accumulated probes, with ties going to exceptions. A route always
executes a prefix of its forced sequence. Both sequences terminate
because their cursors advance monotonically over finite postings.

The chosen cost just before any advance, including its common
prefix, is at most min(D,E). The cheaper route cannot have exceeded
its own complete cost. So each prefix is always bounded by
min(D,E) + m + 1. The cheaper route itself is bounded by min(D,E).
The two prefixes together, with their common setup paid once, cost
at most

```text
2 min(D,E) + m + 1.
```

One can subtract the h probes of common setup from the displayed
bound. If min(D,E) exceeds h and every unfinished route still has
at least one paid probe left, integral costs save one further probe.
Indeed the least charged unfinished prefix then costs at most
min(D,E) - 1 at the start of any advance. A route that has just
visited the largest representable key can instead have a final
zero-cost transition. The displayed bound also covers that case
and immediate completion at setup.

For an independent product, both forced runs visit the same
components up to any annihilating zero. The summed bound is at most
twice the smaller whole-query forced total plus the sum of m + 1
over raced components. This uses the fact that a sum of pairwise
minima cannot exceed either complete sum. The guarantee concerns
successful runs in the stated probe model. It implies no bound on
CPU time, index bytes or physical device traffic.

Traces include all speculative seeks, counts, repetitions and
corrections. `races` counts raced components, `exceptions` counts
components that finished by corrections and `abandoned` counts
probes unique to discarded prefixes. Subtracting abandoned probes
leaves the complete work of the winning routes with setup.

## Diagnostic plan fixed before execution

Use both scales of the deterministic 12-case generator. Scale 1,024
retains the exact prior 10,336 triples and original forced counters
as a regression check. Scale 16,384 has 163,936 triples and SHA-256
`be27d95f7048b49ef3823989fc0c0bb848593d735a5768e7e82eec346f61ae32`.
Each graph has a single concentrated spike, wide dense and disjoint
postings, sparse and inverse postings, duplicated leaf domains, a
failed earlier owner, two mandatory arms and two independent products.
Compare direct, exceptions, auto and race under the same build. Use
the verified common four-order loader and 64 MiB application cache.
The query budget is 128 MiB with a three-second interrupt and a
five-second supervisor limit. Run one low-priority process at a
time with one Rayon thread. No public graph or hosted VM is involved.

At each scale rotate four mode orders over four repetitions, shifted
by the case index. Pair traced and plain runs per mode and alternate
which starts first for each repetition. Each of the 768 fresh workers
answers a transport check followed by an initial and a repeated
request. Retain all 1,536 assignments, including any failures,
and verify each scalar result against the typed construction count.
A fresh process resets its application cache. The OS page cache is
uncontrolled. The existing application-level disk tracing counts
bytes returned by positional reads, including reads that hit the OS
cache. Split index and dictionary bytes and record reads separately.

The supervising process samples the child immediately around the
exchange. The Darwin [XNU task counters](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/bsd_kern.c#L1186-L1242)
supply user plus system CPU, page-ins and OS-attributed disk read bytes.
Use [Mach time-base conversion](https://developer.apple.com/library/archive/qa/qa1398/_index.html)
for CPU. The child CPU interval includes receiving input, parsing,
execution, serialization and reply handling. Worker elapsed time
covers parsing and execution through raw ID production. The empty
transport observation provides a separate overhead reference. All
workers run on a shared host. Record plain and traced durations to
show the cost and variability of enabling traces.

For each route and case keep the lower median of the four observations
separately for initial and repeated requests. Compare the logical
probe bound against forced traces and contrast the corresponding
CPU and byte ratios to the smaller forced value of each metric.
Use plain times, traced index bytes and both sets of OS observations.
Report zero-denominator cases separately. No comparison filters out
a scheduled failure. The observational contrasts do not establish
a production speedup.

For each metric, check whether the forced arm with fewer probes
also costs less. Separate ties in work first, then ties in the metric.
For positive forced minima, count observations where the measured
race ratio exceeds the logical bound divided by the cheaper forced
probe count. That comparison only tests how well probe units transfer
to each metric. Compare traced to plain lower medians for every case
and mode, and report the lower median and maximum of those ratios.

## Shared-host observations

The [record](../../results/optional-race/trials.jsonl.gz) retains
768 workers and 1,536 scalar requests. Every request returned the
expected typed integer. All forced logical counts at 1,024 roots
match the earlier experiment. All 24 scale and case combinations
satisfy their work bounds. The [reduction](../../results/optional-race/report.json)
contains the assignment order, source digests, lower medians and
all case-level contrasts. The per-case product without an OPTIONAL
runs the same single plan in all modes.

| Roots | Direct probes | Exception probes | Auto probes | Race probes | Race ratio median | Race ratio maximum |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 30,748 | 11,155 | 12,092 | 16,149 | 1.988 | 2.006 |
| 16,384 | 491,548 | 164,755 | 181,052 | 231,189 | 1.988 | 2.006 |

Each row sums all 12 cases. Ratios use the cheaper forced value
per case. The owner with a failed earlier conjunction uses 343
probes against the cheaper forced 171, below the bound of 347.
On the spike, auto used 2,051 and 32,771 probes at the two scales.
Exceptions needed five at either scale and the race used nine.
A single high-degree key makes total posting length a poor proxy
for how many keys must be visited. The extra work on several other
shapes makes the race more costly in aggregate than auto.

The next table compares race to the cheaper forced value separately
for each metric. Each cell gives the lower median and maximum of the
12 ratios. Plain CPU is process time, plain elapsed is the worker's
timed interval and traced index bytes count application-level reads.

| Roots | Request | CPU | Elapsed | Index bytes |
| ---: | --- | ---: | ---: | ---: |
| 1,024 | Initial | 1.042 / 1.397 | 1.069 / 1.470 | 1.000 / 1.991 |
| 1,024 | Repeat | 1.270 / 2.093 | 1.290 / 2.098 | all zero |
| 16,384 | Initial | 1.051 / 2.232 | 1.037 / 2.302 | 1.000 / 3.880 |
| 16,384 | Repeat | 1.112 / 2.676 | 1.180 / 2.704 | all zero |

In both scales the smaller logical forced total predicted the
smaller plain CPU value on all eleven untied initial cases and ten
of eleven repeats. The repeat reversal was the disjoint case.
Initial index bytes tied on nine of those eleven at 1,024 roots
and two at 16,384 roots. Every remaining lower index-byte total
agreed with the probe ordering. These observations describe this
fixed set of small synthetic cases.

Two losses illustrate the gap between logical and physical costs.

* At 16,384 roots, disjoint supports cost the race 80,045 index
  bytes against 20,630 for direct. The trace includes bytes from
  the speculative scan of the other support. The logical bound
  allows 65,543 probes against the forced 32,770.
* With two mandatory postings at that scale, repeated race CPU
  took 6,783,000 ns against 2,534,584 ns for exceptions. Race
  used 65,733 probes against 32,868. A count and a seek have
  equal logical charge but can entail different work. Even the
  unraced product shows variation between nominally identical
  plans in separate processes.

All repeated traced requests read zero additional index or
dictionary bytes. Across the entire 1,536 requests the operating
system attributed zero disk bytes and zero page-ins to the workers
during the measured exchanges. No inference about cold device I/O
is possible. Initial application reads can be satisfied by the OS
cache.

The lower median transport CPU was 17,375 and 11,500 ns at the two
scales. The traced to plain CPU ratios over 48 case and mode pairs
had lower medians of 1.189 and 1.236 for initial and repeated small
requests, and 1.113 and 1.117 for large requests. The maximum
CPU ratio was 1.939. Timings include shared-machine variability.
These results give a reason to keep the schedule opt-in.

## Reproduction

From the artifact checkout, reduce and verify the public record on
any supported Python host. The `--full` option also retains all cache
and process counter medians.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-race
python3 -B "$B/factor_race_report.py" "$P/trials.jsonl.gz" "$OUT/report.json"
cmp "$P/report.json" "$OUT/report.json"
python3 -B -m unittest discover -s "$B" -p test_factor_race.py
```

For fresh capture use Darwin and the worker checkout
`802999d9c548bf3b485cf31f8c5e191a57bedcf1`. Set `WORKER` and `OUT`
to separate empty folders and `LOADER` to the checksummed four-order
CLI at `6970eab1b94a4c56be38da709698a2d6f0930c3f`
as in [the earlier diagnostic](optional_mass.md). Both binary
folders contain a revision file with the full source ID and SHA-256
checksums for the revision file and binary. Build and capture with
one Rust job, one Rayon thread and no other workers in this panel.

```sh
B=bench/vldb/wdbench
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --locked \
  --manifest-path "$B/Cargo.toml" --example factor_probe --target-dir "$WORKER/target"
cp "$WORKER/target/release/examples/factor_probe" "$WORKER/"
git rev-parse HEAD > "$WORKER/revision"
(cd "$WORKER" && shasum -a 256 revision factor_probe > checksums)
nice -n 10 python3 -B "$B/factor_race.py" "$OUT/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
python3 -B "$B/factor_race_report.py" "$OUT/trials.jsonl.gz" "$OUT/report.json"
```
