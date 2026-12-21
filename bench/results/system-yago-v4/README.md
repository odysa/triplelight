# When a verified triple can pay for an entire reachability column

Reusing `?s p A` as a positive path witness reduced plain direct work
from 299,792 to **218,694 events** over 56 YAGO probes. Adding a forward
continuation from $A$ reduced work further to **208,569**, yet increased
work on **28 of the 56**. Two probes accounted for 84.86% of that
additional saving. These are logical traversal events on a selected
workload. The experiment leaves engine behavior unchanged.

[The proof](../../../docs/crj-source-credit.md) gives the sharp
simultaneous competitive frontier for ordinary and shared prefix oracles,
including a lower bound against always-correct randomized solvers. It
specifies what the source witness pays for, how to count affected keys
exactly once and why seeks, cache discounts or a different adjacency
order require separate analysis.

## Study design

We reused [the complete 56-query marker study](../system-yago-v3/),
including its graph-equation, Jena ARQ and PyOxigraph references, without
changing any SPARQL. This follow-up is exploratory. All previous results
were available before design. The [source protocol](../../vldb/yago/README.md)
pins the 299,694-triple subset of [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5)
by the YAGO team at Télécom Paris under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
The three groups overlap in facts and query structure. They cannot
estimate the frequency of useful source witnesses in a natural workload.

The [price ledger](credit.jsonl) records 108 sparse cuts over all shared
arrival breakpoints. For the 40 two-target siblings an independent dense
construction checks every candidate assignment and compares it with the
general cut and the [two-target sweep](../system-yago-v2/). Of 56 queries,
41 have a strictly cheaper feasible plan with a continuation. The
[summary](summary.json) contains all aggregate counts, nearest-rank ratios
and per-schedule regressions relative to source credit alone.

The plain row order isolates three ordinary comparisons without an
initial matching. Direct buys only discoveries and exhaustion. Fixed
first pays $t=A$ from source membership and then uses direct discovery.
Credit adds the whole-column proof on a reverse arrival at $A$. Shared
runs credit and schedules the continuation before every paired round.
Each column in the table reports optimal and actual event counts for
its own certificate family.

| Group | Direct OPT / work | Fixed OPT / work | Credit OPT / work | Shared OPT / work |
| --- | ---: | ---: | ---: | ---: |
| 16 classes | 95,724 / 190,014 | 87,563 / 175,126 | 74,656 / 149,312 | 74,458 / 149,254 |
| Siblings 1–20 | 30,513 / 59,446 | 30,513 / 59,446 | 14,855 / 28,202 | 14,317 / 27,456 |
| Siblings 21–40 | 25,524 / 50,332 | 25,524 / 50,332 | 20,883 / 41,180 | 16,104 / 31,859 |
| All 56 | 151,761 / 299,792 | 143,600 / 284,904 | 110,394 / 218,694 | 104,879 / 208,569 |

The fixed target paid 8,620 results, all from the eight parent probes.
In the matched credit run, reverse arrivals paid 26,431 more of 37,371
results. At shared rate one, the continuation instead paid 27,925,
leaving 826 to ordinary discoveries or scans. It used 947 shared events
and 103,811 paired rounds. Explicit inspections fell from 8,719 to 7,334.
These counts exclude constructing the source factor, term lookups,
ordinary set maintenance and the offline calculations.

## Scheduling sensitivity

Every combination of 17 controls and two initial orders was evaluated
on all 56 queries. All 1,904 counts matched their typed reference target.
`Plain` starts with the first row. `Matched` first advances each disjoint
nonfree pair in the original zip until decided or retired, retaining its
prefixes. The simultaneous control purchases both ordinary events even
when a shared purchase settles the pivot in the same round. The rate
controls check the shared result first. The `lead` variant may initially
buy shared events up to the matching allowance in the proof. All rates,
prepayments and matching ablations remain in the ledger.

The table uses initial matching. Gains and losses compare against the
same-order credit-only schedule. Quantiles are per-query ratios
$W/\mathrm{OPT}_*$ for the continuation arms. The credit-only control
uses $\mathrm{OPT}_0$ and has a median and p99 of 2. At this sample size
p99 is the largest observation.

| Control | Work | Gains / losses | p50 | p95 | p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Simultaneous | 208,607 | 28 / 28 | 2.051 | 2.857 | 3.000 |
| 1/16 | 209,055 | 29 / 27 | 2.036 | 5.167 | 32.818 |
| 1/8 | 208,813 | 30 / 26 | 2.039 | 3.100 | 16.818 |
| 1/4 | 208,694 | 28 / 28 | 2.026 | 2.700 | 8.818 |
| 1/2 | 208,601 | 28 / 28 | 2.023 | 2.500 | 4.818 |
| 2/3 | 208,602 | 28 / 28 | 2.051 | 2.667 | 3.909 |
| 3/4 | 208,604 | 28 / 28 | 2.051 | 2.750 | 3.545 |
| 1 | 208,569 | 28 / 28 | 2.040 | 2.786 | 2.818 |
| 1/2 with lead | 208,561 | 28 / 28 | 2.023 | 2.396 | 4.818 |

The smallest total beats the unit-rate total by eight events and has a
higher maximum ratio. Matching and prepayment have small effects in
this study. Prepayment saved 34 events on the simultaneous control and
zero at shared-first rate one. For the fixed source and direct proof
ablations the large savings come from what can certify a column.

* **Sibling 33** needs 2,337 ordinary events offline or 11 shared
  events. Online work fell from 4,674 to 31 at rate one. With rate
  1/16 it took 361 events, close to the worst-case ratio of 33
  against the stronger comparator.
* **Sibling 35** fell from 3,974 to 25 events at rate one. Together
  with sibling 33 this accounts for 8,592 of the 10,125 saved events.
  Excluding both as a sensitivity check gives 210,046 versus 208,513,
  a saving of 0.73% across the remaining 54.
* **Sibling 27** regressed from 58 to 78 despite OPT falling from
  29 to 28. Two paired rounds disappeared, but 24 continuation
  events were paid. The selected shared optimum uses only its first
  event. The simultaneous control consumed 80 events.
* **Sibling 26** has an offline improvement of five events. The online
  schedule made exactly the same 2,812 paired rounds plus nine shared
  events. Prepayment provides no safeguard against an unhelpful tail.

## Adversarial checks and limitations

[The finite lower-bound generator](../../vldb/crj/oracle/credit_bound.py)
checks both coupled hidden-edge alternatives at each of 1,679 prefix
allocations, preserving exposed sorted neighbors, root degrees, input
factors, graph universe and predicate edge count. The [witness ledger](bound.jsonl)
also checks 279 fixed hidden inputs for the randomized proof. The finite
completion-time inequalities can exclude some ratios without an additive
constant. Failure to exclude a ratio does not establish achievability.

[The stress runs](rates.json) isolate each possible winning tape for seven
rates at hidden depths 48 and 192. The two ordinary cases cost
$(2+\lambda)h$ and the shared case costs $(1+2/\lambda)h-2$ at these
integer-aligned depths. Exhaustive tests cover 5,376 nonempty source
factor, anchor, orientation and closure combinations over every directed
three-node graph, plus 100 seeded weighted cases and isolated/off-graph
keys. The expanded verifier enumerates every shared prefix and compares
counts to a separately computed transitive closure.

No mode changes a Rust default. Neither oracle measures physical bytes
or a wall-clock bound. In particular the lower-bound graphs have direct
hidden edges that an indexed point lookup might test cheaply. A shared
cache, a compressed seek or a direct intersection of $A$'s posting with
the target factor warrants a separate physical experiment.

## Applicability to WDBench

All 2,658 pinned WDBench wrappers project `SELECT *`. None contains a
`COUNT` expression. The [frozen static classification](../crj-reference/static.json)
has 17 candidates with a simple closure and both endpoints statically
bound, ten plus and seven star. [None of these](wdbench.json) contains
a direct link between a variable and a fixed term in either direction
using any simple closure's predicate, even ignoring variable alignment
and join order. The [screen](../../vldb/crj/classification/source_credit.py)
lowers sequences with fresh interior variables and checks its link and
closure counts against the frozen parser output. This rules out the
specific fixed-term credit on that cohort. Other rewrites and unbound
closures are outside this check.

## Reproduction

Offline tests and receipt checks need Python 3.11 or newer. To regenerate
the ledger, first prepare the [pinned public YAGO panel](../../vldb/yago/README.md).
The driver validates the existing panel, uses PyOxigraph 0.5.13 for
N-Triples parsing, writes a fresh directory and compares all deterministic
receipts byte-for-byte.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/oracle -t .
python3 -B -m unittest discover -s bench/vldb/yago
python3 -B bench/vldb/yago/yago_credit_report.py bench/results/system-yago-v4
bash bench/vldb/yago/replay_credit.sh "$YAGO_WORK/panel" "$NEW_PRIVATE_DIRECTORY"
```

The optional WDBench replay uses a private checkout at
`6767ee2612ad0cde510c3e2791f4ad7acf7794ab` containing `Queries/`.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/classification
python3 -B bench/vldb/crj/classification/source_credit.py "$PRIVATE_WDBENCH" bench/results/system-yago-v4/wdbench.json
```
