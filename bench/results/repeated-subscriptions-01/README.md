# Can a query plan survive an update when its answers cannot?

A dependency review tool asks which applications reach a set of suppliers.
After a lockfile edit it asks the same questions again. Some answers change.
The list of questions still tells us which lookups will repeat and when
we will need each slot again. **How much would it help to know the changes
before deciding which answers to keep?**

We gave one optimizer both editions of the subscription, the exact set of
changed words and 64 payload slots. We gave a second optimizer one ordered
subscription, the same tariffs and an empty store at the start of each
edition. Its compiled plan works on both editions.

The price of discarding every answer between editions was **193 units**
across 40 rosters. Directly encoding which slot to read or write took
**8,704 units** in the same accounting. In this experiment, shrinking the
instructions is a larger opportunity than keeping more old answers.

These are exact costs in a model of shared reads, writes and validation.
Traversal, invalidation, planning, memory and end-to-end costs remain
open. This packet has no effect on TripleLight defaults.

## Reproduce

Run from this directory with Bash and Python 3.12. Verification uses the
standard library. On Linux, `sha256sum -c SHA256SUMS` also works.

```sh
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 bash replay.sh
```

The replay checks the inputs and certificates, compiles the programs
before reading either answer table, executes every occurrence and compares
[the full report](report.json) byte for byte. It also runs the [small state
search](tiny/tiny.py), [interval enumeration](tiny/arcs.py) and
[adversarial tests](tests.py). Optional [plan discovery](MODEL.md#finding-the-witnesses)
recreates the schedules and lower bounds from the inputs.

```mermaid
flowchart LR
  Q[One ordered subscription] --> P[Plan one edition]
  P --> V[Verify prices and compile slot instructions]
  V --> R[Clear slots and replay twice]
  V --> S[Opt in to specific crossings]
  A[Old and new answers] --> T[Check every output bit]
  A --> D[Exact invalidation set]
  D --> S
  D --> O[Optimize across the update]
  Q --> O
  R --> T
  S --> T
  O --> C[Compare integer costs]
  T --> C
```

## What the comparison says

Each row aggregates ten rosters. Fresh means finding the cheapest
joint cover at every batch with no retention. Reset and optimum include
writes and applicable survivor fees. The fraction saved is
`(fresh − reset) / (fresh − optimum)`. The last two columns bound the
gap before and after learning which answers changed. Both use the same
single-edition prices. [The certificate](MODEL.md#pricing-the-boundary)
takes the better bound on each roster separately.

| Project | Fresh | Reset | Optimum | Gap | Fraction saved | Bound before | Bound after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| uv | 7,464 | 5,408 | 5,400 | 8 | 99.61% | 528 | 8 |
| deno | 41,344 | 18,364 | 18,364 | 0 | 100% | 1,274 | 0 |
| rust | 36,892 | 16,398 | 16,213 | 185 | 99.11% | 1,254 | 455 |
| rg | 1,212 | 1,074 | 1,074 | 0 | 100% | 106 | 0 |
| All | 86,912 | 41,244 | 41,051 | 193 | 99.58% | 3,162 | 463 |

The retrospective test specified at least 90% of available raw savings
**within every project**. All four pass. Reset equals the optimum on 27
rosters. Eight have zero opportunity even with perfect information. Their
individual fractions are undefined. The optimum pays 35,046 for service,
5,820 for writes and 185 for crossings, with 29,406 hits in 48,992 uses.

Changing the updates can reverse the conclusion. With the same orders
and **no invalidations**, the fixed program saves 528 more units in uv.
The blind bound is also 528. Reset then captures exactly 79.57% of the
available savings. In rg the program saves 86 more units, so the share is
at most 61.61%. These two feasible programs alone overturn the project
test. [The tight worst cases](LIMITS.md) cover schedules beyond these inputs.

## Including instructions

One unit buys one 64-bit instruction word read. Every batch is padded
separately. Each roster starts empty on both editions. Recency policies
refresh requested keys in batch order, evict from the front when full
and pay only for new writes that survive the batch. The lookahead
variants retain a requested word only if it appears again in the
indicated number of later batches. They read one presence bit per
request. Full lookahead knows future presence and still uses recency
to resolve competition for space.

| Policy | Two-edition cost | Wins / ties / losses against fresh |
| --- | ---: | ---: |
| Admit immediately | 74,324 | 26 / 0 / 14 |
| Next four batches | 68,776 | 29 / 3 / 8 |
| Next eight batches | 60,066 | 30 / 2 / 8 |
| Full future presence | 51,452 | 30 / 2 / 8 |
| Reset with one keep bit and a directory | 45,980 | 30 / 2 / 8 |
| Reset with one direct slot byte | 49,948 | 28 / 0 / 12 |

Counting reads lowers the fraction saved to **89.25%** for bits and
**80.60%** for bytes against the same raw comparator. The bit policy
needs a directory. Its lookup and memory costs are unpriced.
The direct policy beats full presence by 1,504 units in aggregate and
loses 25 of 40 comparisons. Excluding deno reverses the result by 892.

Setup can dominate. A separate lookahead estimate charges one unit per
possible word, three per demand and one per stored flag word, totaling
84,665 once. Plan construction for reset remains unpriced. Its direct
instructions alone need 4,352 word writes if materialized once. To beat
full presence strictly over this pair of editions, **extra** setup over
that control must stay below 1,504 units. No setup advantage follows.

## Keeping selected answers across the update

We tested two ways to keep the same plan and carry only values that fit
its read and write order. Both need reliable invalidation. A clean link
can save a first read. Its survivor fee replaces a write. Dirty links
use ordinary service. [The compiler and proof](MODEL.md#periodic-slots)
explain which links are possible.

| Program | Planned links | Clean links | Raw work | Extra header reads | With instructions | Wins / ties / losses vs direct reset |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rotate addresses | 1,178 | 79 | 41,154 | 159 | 50,017 | 5 / 8 / 27 |
| Rotate, reversed tie order | 1,178 | 82 | 41,151 | 159 | 50,014 | 5 / 8 / 27 |
| Fixed addresses | 1,098 | 79 | 41,154 | 0 | 49,858 | 13 / 27 / 0 |
| Fixed, reversed tie order | 1,098 | 82 | 41,151 | 0 | 49,855 | 13 / 27 / 0 |
| Pin uninterrupted chains | 1,154 | 78 | 41,155 | 0 | 49,859 | 13 / 27 / 0 |

The main rotating plan recovers 90 of 193 possible units, below half,
then loses the saving to its header. The main fixed program saves the
same 90 with no header. **One extra unit per dirty link** raises its
cost to 50,877. One extra generation check per roster raises it to
49,898 with 27 individual losses if charged only to this variant.
Identical checks on both sides cancel. No result here demonstrates
that the extra validation is affordable.
