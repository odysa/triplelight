# When skipping more edges costs time

**An index of the oldest unresolved vertices saved 374 of 717,598 edge seeks on one WDBench query. It saved no measured workspace.** The revised traversal took 3.56% longer on embedded Rust repeats and 2.18% longer on first HTTP requests by paired geometric mean. Both regressions survived every single-block omission. This result argues against enabling the index by default.

![Paired probe counts, measured workspace and sensitivity of elapsed time to individual blocks](budget.svg)

[Full results](RESULTS.md) · [All 236 requests](data/calls.tsv) · [Per-block comparisons](pairs.tsv) · [Every slower block](losses.tsv) · [Memory and CPU changes](service-pairs.tsv)

## What can a probe still change?

The selected query asks which vertices can return to themselves by a nonempty path using either of two relations. A nontrivial strongly connected component qualifies each of its vertices. A singleton needs a self-loop. The graph contains 1,253,567,798 triples. Both strategies intersect endpoint domains and search the induced graph on 179,616 candidates.

The [previous trial](../path-union-wd-bits-01/README.md) used a paged Gabow traversal with two stacks represented by bitmaps. A vertex can stay active after its depth-first call returns. While searching a component, an edge to an earlier active slot can join it to an older component. A target already in the current suffix cannot change membership except through a singleton self-loop. Slot age follows discovery order and differs from rank in the sorted candidate column.

| Arm | Executable | Behavior |
|---|---|---|
| Paged | Baseline rebuilt for this study | Checks bucket membership after seeking and already skips visited ranks when no older component exists |
| Age minima | Revised | Tracks the oldest active slot per 64-rank bucket and skips ranges without a relevant older slot |
| Paged off | Same executable as Paged | Ordinary plan with selector unset |
| Age off | Same executable as Age minima | Ordinary plan with selector unset |

Both enabled arms use `TL_PATH_UNION=sparse` before worker launch. The feature remains off by default. The revised traversal considers fresh ranks and possible singleton self-loops separately. A seek can overshoot its requested rank, so the actual hit still needs checking. The implementation borrows upper bitmap words for subtree minima during search and rebuilds the masks for enumeration. This keeps the charge stable while adding maintenance and lookup work. See the [two-file change and earlier rejected layout](../path-union-age-source-01/README.md).

## What the traces establish

All **34 traced pairs** showed exactly the same reduction. Edge seeks fell from 717,598 to 717,224, a **0.0521%** change. Including fill and order probes, total seeks fell from 1,287,964 to 1,287,590, or **0.0290%**. These counts record storage seek calls. They reveal neither the cost of an avoided probe nor how many ranks were skipped. The [accounting table](accounting.tsv) preserves each trace.

The two arms share the same sparse marker and memory layout. Build receipts and the registered assignment identify the requested solver. A marker alone cannot identify it. Timed services emitted no markers. Their comparisons rely on separate high-budget diagnostics, with no claim of per-request activation.

* **At 1 MiB**, both searches peaked at 491,508 component bytes. Both returned all 235 correct terms on 12 of 12 fresh confirmation launches per interface.
* **At 2, 4 and 1,024 MiB**, both peaked at 524,436 bytes. The difference from 1 MiB comes from additional stack metadata. Both needed one 512-entry page for a maximum of 75 active vertices and depth 27.
* **Process effects varied.** At 1 GiB, Age minima had lower peak worker RSS in five of eight Rust pairs and seven of eight HTTP pairs. Whole-worker user CPU time rose in five Rust pairs and six HTTP pairs. These counters cover startup, both passes and shutdown. They do not identify the cost of one search operation.

The [capacity calculation](capacity.tsv) accounts for compressed IDs, slot metadata, bucket pointers and overlapping bitmap charges. The worker RSS and cgroup peaks in [resources.tsv](resources.tsv) cover broader scopes. The signed [service deltas](service-pairs.tsv) use Age minima minus Paged. At positive active peak `a` and capacity `c`, both stacks together cost `2H(c) + 24 ceil(c / 512) + 8 min(c, 512 ceil(a / 512))` bytes, where `H` counts the bytes in a 64-way bitmap hierarchy including the one-word root. Replay inverts this charge and requires the fully populated stack to fit alongside retained IDs and fixed search charges. The trace does not record exact capacity. Rounded charges permit 70,081–70,144 slots at 1 MiB and 179,585–179,616 at larger allowances. Only one slot page was exercised.

## Timing and losses at 1 GiB

Each ratio divides Age minima time by Paged time in the same block, interface and pass. Values above one mean longer elapsed time. The last column drops each block in turn and recomputes the geometric mean.

| Native clock | Geometric mean ratio | Slower blocks | Worst ratio | Omit one range |
|---|---:|---:|---:|---:|
| Rust first | 0.9989 | 3/8 | 1.0385 | 0.9934–1.0024 |
| Rust repeat | 1.0356 | 6/8 | 1.1144 | 1.0248–1.0431 |
| HTTP first | 1.0218 | 6/8 | 1.1015 | 1.0110–1.0317 |
| HTTP repeat | 1.0075 | 6/8 | 1.0669 | 0.9993–1.0249 |

**Rust repeat block 1 regressed by 11.44%.** Rust first and HTTP repeat change direction under single-block omission. The HTTP repeat p50 improved by 3.7 ms even as six paired blocks slowed down. A retrospective split of first HTTP requests gave a ratio of 1.0500 with Age minima earlier in the block and 0.9944 with it later. Each subset contains four blocks. Predecessors and sequence also change, so the split cannot isolate an order effect.

![Embedded Rust native request times and all paired differences](rust.svg)

![Loopback HTTP native request times and all paired differences](http.svg)

Embedded Rust native time covers ID execution and excludes typed export. Loopback HTTP includes connection and full response drain. Wall time covers the client exchange, excluding startup, grading and archival. The [latency table](latency.tsv) reports both clocks, empirical nearest-rank percentiles and correct requests divided by summed request seconds. With eight observations, p95 and p99 both equal the maximum. [Refusal durations](time-to-limit.tsv) are separate. Neither selector-off arm answered the target at any tested allowance. No successful ordinary-plan latency, build-drift estimate, clean stock control or concurrent throughput comparison is available.

## Admission and independent verification

* **Coverage.** The 172 workers made four pilot, 56 diagnostic, 128 timed and 48 confirmation calls. The [phase ledger](data/phases.tsv) retains 156 matches, 80 memory refusals, zero timeouts and zero mismatches. All limits came from selector-off target calls. Forty HTTP failures returned status 503. Diagnostic and timing audits exited 3 because of the limits. No failed request was replaced.
* **Answers.** A separate HDT reader built forward and reverse projections and ran a two-pass component search. Offline review checked the original transcript and typed bodies. A separate decoder verified strict UTF-8, projection, exact IRI values and multiplicities on all successful replies. All 24 single-relation controls matched their 30-, 46- or 204-row reference without a union marker. HDT validates answer terms. The candidate count comes from engine diagnostics.
* **Two gates.** Each enabled arm and interface qualified for confirmation through the 1 MiB diagnostic, three correct controls and consistent applicable counters. Direct credit requires both marker acceptance and an exact answer. The high-budget gate used the 1 GiB diagnostic and controls independently. Each timed contrast required eight correct blocks per arm. Confirmation supplied no timing credit or exclusion rule.
* **Order.** Rust used row 1, 2, 4, 3 in the arm order above and its three cyclic translations of the labels. Each row was followed by its reverse. Every arm occupied each position twice and every ordered adjacency occurred twice per interface within rows. HTTP mirrored Rust. Interface precedence alternated. Carryover across blocks was uncontrolled. First and repeat share one worker. Traced confirmation used the four-row order Paged first, Age minima first, Age minima first, Paged first, repeated three times in Rust and mirrored in HTTP.
* **Host.** One frozen Linux x86-64 boot, eight logical CPUs, four Rayon threads, 6,144 MiB cache target, 12 GiB cgroup limit and zero swap. The request deadline was 60 seconds plus two seconds of grace. Workers queried the stock graph while a second image stayed idle. Two zero-residency checks preceded each launch. Startup and readiness could warm pages. Device caches were uncontrolled.
* **Limits.** This was a previously studied two-relation query. The [budget](../path-union-wd-budget-01/README.md), [sparse](../path-union-wd-sparse-01/README.md) and paged packets used the same boot and frozen graph. Paged was rebuilt with different executable hashes. Earlier timing samples and confirmations are excluded. This case cannot establish a crossover threshold, general slowdown, population tail or corpus-wide benefit.

## Offline replay

Install at `bench/results/path-union-wd-age-01`. Compare `SHA256SUMS` with a trusted release. The standard-library verifier checks the redacted ledgers, reconstructs the schedule and gates, and regenerates the quantitative report, eight tables and three charts. Join [calls](data/calls.tsv), [workers](data/workers.tsv) and [traces](data/traces.tsv) by phase and unit. A dash means a value was unavailable or inapplicable. Recomputing RDF answers requires the restricted data.

```sh
sh verify.sh python3.12
sh verify.sh python3.14
python3.12 -IBS -Werror verify.py --summary > ../age-summary.json
python3.12 -IBS -Werror verify.py --out ../age-replay
```

The output directory must be new. With the companion packets installed, the following command also checks answer commitments, recovers both cumulative patches and compares common counters with earlier studies. For the previous paged trial, it also checks all 34 incumbent profiles by interface, allowance, phase and block, accounting for changes in worker order. No latency comparison uses a prior study.

```sh
python3.12 -IBS -Werror verify.py \
  --source ../path-union-wd-01/source \
  --producer ../path-union-age-source-01 \
  --prior ../path-union-wd-budget-01 ../path-union-wd-sparse-01 ../path-union-wd-bits-01
```

The source verifier uses digest-pinned companion code and data. It checks 20 changed bodies and 642 manifest entries per build. Add `--archive FILE` alongside `--producer` to apply and reverse both patches on the exact 632-file tar. The [source identities](../path-union-age-source-01/identity.json) use revision `56228c321436fb82d59cb467b9b6cee4ba511db8` with identical selected base files. The companion's synthetic build details refer to other experiments. The restricted Linux checks compared all source bodies against staged trees, checked four executable receipts and retained 801 and 805 passing tests with 15 ignored per build. Receipt agreement cannot certify compilation provenance.

| Input | Commitment |
|---|---|
| Linux base revision | `c70db09a0247c7dffbc7c144d10b157cda04bc6e` |
| Linux base tar | `db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f` |
| Paged cumulative patch | `b83a972320baef770f550afc66a49647ddc8f3b0c6a1736bed497874cd3ebd60` |
| Age minima cumulative patch | `c5a3e7d8d5d284a94b32021e9f636f814498d3c578de73ee701556d8c4954372` |
| Two-file incremental patch | `bcda21e48544802f965bec76b29e840a0a732cd7251cb818fe5f5f4e2d700ced` |
| Companion source identity | `9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590` |
| HDT receipt | `f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5` |
| Joint typed answer digest | `c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3` |
