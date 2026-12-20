# Sharing a negative proof or pricing repeated work

A search can save disk-index lookups and still be slow. Replaying the
same cached adjacency list for many roots costs CPU, memory and queue
updates. We tested two responses to that problem.

* A **closed frontier** can prove a negative without replaying a whole
  suffix of cached cells. On six deliberately conflicting cases this
  reduced meeting events from 267,410 to 27,262 at the same 5,388
  distinct reads. It had no effect on work in 54 held-out cases.
* A **weighted schedule** charges for both new postings and deliveries
  to individual roots. This gives a provable guarantee against an exact
  joint optimum. None of the three prices reliably improved observed
  speed on the three timed suites.

Both operators are opt-in. The [distinct-read baseline](crj-posting-experiment.md),
[proofs and exact cuts](crj-posting-oracle.md#pricing-both-readings-and-per-root-work)
and [independent dispatch checker](../bench/vldb/crj/priced_effects.py)
separate the cost claims from the timing experiment.

## Operators

```mermaid
flowchart LR
  subgraph Before
    A[Unresolved pair] --> B[Deliver cached events]
    B --> C[Buy two missing cells]
  end
  subgraph Closed_frontier
    D[Check earlier positives] --> E{Sole pending vertex inside a closed set?}
    E -->|Yes and goal outside| F[Negative certificate]
    E -->|Otherwise| G[Ordinary union search]
    G -->|Exhausted root| H[Retain largest completed set by root ID]
    H --> D
  end
  subgraph Weighted
    J[Inspect both next events] --> K[Raise dual by smaller residual cost]
    K --> L[Pay shared posting before private delivery]
    L --> M[Deliver every fully funded front]
    M --> N{Proof?}
    N -->|No| J
  end
```

### Closed frontier

After a root has exhausted its search, its seed and discovered vertices
form a set closed under the oriented edge relation. Every posting in the
set is already paid for. Keep a reference to the largest exhausted
nontrivial search in each direction. No new membership table is needed.
A new pivot or a list end can leave just one pending vertex. If this
vertex is in the set and the goal is outside, no remaining path reaches
the goal. The earlier positive check is essential. Other pivots can
resume the cursor, which stays where it was.

The [lazy resolution lemma](crj-posting-oracle.md#invariance-under-lazy-free-resolution)
shows why the ordered sequence of paid rounds is preserved for the
same demand stream. The implementation never cancels the second event
of a billed pair. It tracks actual events, including optional earlier
intersections. A closed-set verdict can save deliveries that the
ordinary prefix model treats as mandatory. It must be classified
separately when charging deliveries.

### Two prices

For each oriented posting we buy one shared token at integer price
$\alpha$. Every individual delivery also needs a private token costing
one. At an unresolved pair, let $\delta$ be the smaller remaining cost
of the two fronts. Give both fronts $\delta$ credit. Spend credit first
on a missing cell, then on the single private token. Only shared credit
can be fractional relative to its price. An entirely prepaid cell may
wait for a delivery, and several roots may reach it. The first delivery
performs the actual read. Both fully funded fronts must advance.

With $U$ distinct reads, $F$ funded cells, $E$ deliveries and $Y$ the
sum of the dual increments, the verifier checks

$$
U \le F,\qquad \alpha U+E \le \alpha F+E \le 2Y,\qquad
Y\le J^*_{\alpha,1}.
$$

The last inequality is checked numerically where we have the joint cut.
The proof requires fixed deterministic searches. On square families the
component optima can conflict even offline. The [separation and upper
bound](crj-posting-oracle.md#pricing-both-readings-and-per-root-work)
explain the dependence on the number of roots. The prices below are
sensitivity controls, without a calibration to nanoseconds.

## Same-boot trials

The reference for both experiments was `adf1826b`. The first used
`5675efd5` with driver `38db8f12`. The second used `24c8d51d` with
driver `2bf00427`. Each ran on one GCP n2-highmem-4 boot with four
threads, statistics off, 128 MiB of cache, a 256 MiB query limit and
a ten second timeout. Each store was built and verified by the
reference. Timing used two rotated, mirrored blocks, fresh workers,
one warm-up per query and three measured repetitions. Diagnostics
ran in separate processes. These are warm serial trials.

Each row below reports work from one untimed pass, peak charged MiB,
geometric mean speed relative to meeting on the same cases, latency
quantiles in milliseconds, serial throughput and peak process RSS in
MiB. Ratios above one favor the named policy. Independent typed
results cover successful attempts including warm-ups. All arms,
including the direct proof variants and per-query losses, are available
in the linked records. Values from separate blocks are paired by case
before averaging. No row is pooled across the two builds.

### Closed-frontier ablation

[All 19,920 attempts](../bench/results/crj-posting-frontiers/) matched.
The 15 targeted cases add a family in which the opposite traversal
becomes very cheap after the first pivot. A cached prefix can be much
more expensive to deliver than the work saved in the other direction.

| Split | Policy | Events | Seeks | MiB | Rust | HTTP | Rust p50 / p95 / p99 | HTTP p50 / p95 / p99 | Rust / HTTP QPS | Rust / HTTP RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| held | meeting | 149,682 | 149,682 | 3.05 | base | base | 0.238 / 4.138 / 172.694 | 0.730 / 5.533 / 188.646 | 238.3 / 202.6 | 31.4 / 89.8 |
| held | memo-meeting | 149,682 | 11,133 | 3.08 | 1.007 | 0.987 | 0.237 / 4.136 / 173.556 | 0.736 / 5.291 / 186.927 | 239.4 / 204.3 | 32.4 / 75.9 |
| held | union-meeting | 149,679 | 11,022 | 3.08 | 1.021 | 0.987 | 0.241 / 4.122 / 175.883 | 0.744 / 5.430 / 188.929 | 237.8 / 203.3 | 32.5 / 86.7 |
| held | seal-meeting | 149,679 | 11,022 | 3.08 | 0.997 | 0.998 | 0.248 / 4.087 / 174.894 | 0.708 / 5.243 / 187.951 | 234.8 / 205.1 | 32.2 / 86.5 |
| tails | meeting | 285,264 | 285,264 | 2.17 | base | base | 0.547 / 8.452 / 8.746 | 1.003 / 10.029 / 11.059 | 397.8 / 311.5 | 33.4 / 89.5 |
| tails | memo-meeting | 285,264 | 180,780 | 5.65 | 0.790 | 0.791 | 0.689 / 14.174 / 15.598 | 1.344 / 15.496 / 16.312 | 280.5 / 234.8 | 59.2 / 109.7 |
| tails | union-meeting | 215,388 | 76,296 | 5.65 | 0.947 | 0.955 | 0.402 / 14.236 / 15.684 | 1.048 / 15.543 / 17.657 | 421.8 / 331.6 | 41.4 / 107.5 |
| tails | seal-meeting | 76,296 | 76,296 | 5.65 | 1.739 | 1.370 | 0.216 / 14.475 / 16.660 | 0.895 / 17.178 / 19.159 | 637.5 / 420.5 | 47.3 / 121.6 |

The shortcut decided 660 pivots on the targeted cases. The delivery
count fell by 139,092, with no change to the number of purchases. The
embedded diagnostic scheduler interval fell from 28.90 to 17.68 ms.
Probe time was about 5.66 ms in both arms. Relative to union, the
measured geometric means were 1.836× embedded and 1.435× HTTP.
The largest private-list case still ran at 0.522× the speed of meeting
in Rust. On held-out cases the shortcut fired zero times. The same
comparisons against union were 0.976× and 1.010×.

### Fixed-price ablation

[All 35,022 attempts](../bench/results/crj-posting-prices/) matched.
The six additional cases pit long shared forward lists against shorter
private reverse lists and include the inverse construction. Every
joint-price worker agreed with the independent schedule, dual and
funded count on each of the 21 targeted cases in both orientations
and interfaces.

| Split | Policy | Events | Seeks | MiB | Rust | HTTP | Rust p50 / p95 / p99 | HTTP p50 / p95 / p99 | Rust / HTTP QPS | Rust / HTTP RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| held | meeting | 149,682 | 149,682 | 3.05 | base | base | 0.235 / 4.141 / 171.174 | 0.720 / 5.401 / 188.231 | 239.1 / 202.8 | 31.4 / 86.2 |
| held | union-meeting | 149,679 | 11,022 | 3.08 | 0.944 | 0.983 | 0.238 / 4.199 / 174.221 | 0.724 / 5.400 / 188.979 | 235.4 / 198.0 | 32.4 / 76.1 |
| held | seal-meeting | 149,679 | 11,022 | 3.08 | 0.984 | 0.996 | 0.236 / 4.087 / 172.989 | 0.719 / 5.494 / 188.241 | 241.4 / 203.9 | 32.4 / 92.9 |
| held | weighted1-meeting | 149,681 | 11,095 | 3.08 | 0.955 | 0.987 | 0.235 / 4.165 / 172.821 | 0.724 / 5.608 / 190.530 | 241.1 / 201.6 | 31.8 / 86.9 |
| held | weighted4-meeting | 149,681 | 11,058 | 3.08 | 0.973 | 0.992 | 0.239 / 4.149 / 172.152 | 0.735 / 5.600 / 188.496 | 240.3 / 203.8 | 31.8 / 89.1 |
| held | weighted16-meeting | 149,680 | 11,033 | 3.08 | 0.998 | 0.971 | 0.238 / 4.140 / 172.734 | 0.748 / 5.450 / 187.769 | 241.3 / 202.2 | 32.4 / 85.6 |
| tails | meeting | 285,264 | 285,264 | 2.17 | base | base | 0.539 / 8.334 / 8.926 | 0.984 / 9.405 / 9.604 | 400.0 / 323.7 | 33.3 / 89.6 |
| tails | union-meeting | 215,388 | 76,296 | 5.65 | 0.927 | 0.965 | 0.424 / 13.984 / 15.888 | 1.044 / 15.331 / 17.450 | 423.1 / 336.6 | 45.4 / 97.6 |
| tails | seal-meeting | 76,296 | 76,296 | 5.65 | 1.746 | 1.389 | 0.199 / 14.511 / 17.198 | 0.899 / 16.511 / 18.531 | 643.9 / 456.5 | 47.3 / 121.6 |
| tails | weighted1-meeting | 233,022 | 128,373 | 5.65 | 0.818 | 0.828 | 0.673 / 14.349 / 15.655 | 1.281 / 15.471 / 18.001 | 306.2 / 237.9 | 47.4 / 121.6 |
| tails | weighted4-meeting | 202,308 | 97,164 | 5.65 | 0.882 | 0.863 | 0.580 / 13.461 / 16.370 | 1.317 / 15.403 / 16.206 | 353.3 / 279.7 | 45.4 / 121.6 |
| tails | weighted16-meeting | 189,600 | 82,476 | 5.65 | 0.943 | 0.919 | 0.486 / 13.867 / 16.185 | 1.086 / 15.288 / 16.996 | 400.1 / 306.7 | 47.4 / 115.5 |
| tradeoff | meeting | 38,720 | 38,720 | 0.36 | base | base | 0.423 / 2.860 / 2.918 | 1.240 / 3.802 / 3.859 | 875.9 / 524.9 | 18.8 / 59.3 |
| tradeoff | union-meeting | 267,410 | 5,388 | 1.88 | 0.406 | 0.578 | 0.951 / 12.778 / 12.981 | 1.711 / 14.580 / 17.004 | 221.3 / 180.0 | 28.8 / 79.3 |
| tradeoff | seal-meeting | 27,262 | 5,388 | 0.39 | 0.934 | 1.068 | 0.452 / 2.527 / 2.864 | 1.054 / 3.988 / 4.356 | 945.6 / 542.8 | 18.8 / 67.3 |
| tradeoff | weighted1-meeting | 47,292 | 11,572 | 0.92 | 0.722 | 0.893 | 0.611 / 3.998 / 5.063 | 1.372 / 5.980 / 6.136 | 620.6 / 393.6 | 22.8 / 85.3 |
| tradeoff | weighted4-meeting | 72,408 | 11,722 | 1.25 | 0.547 | 0.716 | 0.817 / 5.538 / 5.825 | 1.343 / 8.504 / 8.956 | 442.7 / 292.4 | 26.8 / 103.3 |
| tradeoff | weighted16-meeting | 164,502 | 12,264 | 2.16 | 0.335 | 0.507 | 1.274 / 17.098 / 79.726 | 2.062 / 17.773 / 51.241 | 166.4 / 145.7 | 26.8 / 103.3 |

For the six square cases the 16-unit schedule actually purchased more
distinct cells than the one-unit schedule. The online policy is
competitive at each price. Its read count need not decrease as the
price increases. The exact optimum has the stronger concavity property
checked by the offline verifier. The closed-frontier operator used a
different proof rule and improved the geometric mean against union by
2.299× embedded and 1.848× HTTP. Relative to ordinary meeting the
same comparison was 0.934× and 1.068×. This distinction matters when
choosing a baseline. The held-out effects varied around parity,
including a reversal of the small Rust difference between seal and
union in the two builds.

### Real-data cross-check

For the ten expanded WDBench requests the
[60 fixed-price checks](crj-posting-oracle.md#fixed-price-checks)
found lower weighted cost than simple memoization in all six
aggregates. Repricing the ordinary union schedule was cheaper still.
The joint minimum strictly exceeded the lower bound obtained by
separately minimizing each component. The experiment concerns selected
eligible queries and fixed request order. It does not support a
whole-corpus, cold-cache or concurrent service speed claim.

## Reproduction

```sh
d=bench/vldb/crj
r=bench/results/crj-posting-oracle/mixed
python3 -B -m unittest discover -s "$d/postings" -t .
python3 -B -m bench.vldb.crj.postings.mixed | cmp - "$r/report.json"
python3 -B -m bench.vldb.crj.postings.mixed --exhaustive | cmp - "$r/exhaustive.json"
for trial in frontiers prices
do
    out=bench/results/crj-posting-$trial
    python3 -B "$d/replay_campaign.py" "$out" | cmp - "$out/summary.json"
    python3 -B "$d/priced_effects.py" "$out" | cmp - "$out/effects.json"
done
bash "$d/posting_frontiers.sh" "$base" "$frontier" "$new_frontier_dir"
bash "$d/posting_prices.sh" "$base" "$priced" "$new_priced_dir"
```

The two shell commands require [binary directories](crj-producers.md#reproduction-and-independent-validation)
at the pinned revisions and unused scratch paths on Linux. The raw
local output includes boot and executable checks. The repository
contains executable digests, sanitized ledgers, summaries and the
derived comparisons.
