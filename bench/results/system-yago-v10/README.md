# What survives when both retrieval orders can cooperate?

**On all three graphs the largest read improvement came from sharing a
native object scan.** On the expanded YAGO subset, for paired lookups
at distinct objects, that step saves 165,113,643 byte-equivalents over
optimizing the lookups separately. Additional alternate locators save
only 3,357. The simpler object scan also allows 563 more stored bytes
to be removed at its own read optimum.

These are exact charges under the [two-order model](../../../docs/pos-routing.md)
on measured frame geometry. They give no wall-time, production query
plan, ingestion or total-memory comparison. The complete
[protocol and replay](../../vldb/yago_routing/README.md) cover the
[anonymous anchor ranges](anchors.json.gz), [116 comparisons](summary.csv),
[placements and certificates](receipts.json.gz) and [typed sample](typed.json).

## Scope and support

Every source triple supplies an anchor. `mirror` looks up one
predicate–object pair and one subject–object pair sharing that
object. `next` uses the next distinct object of the same subject
for the second pair. The two lists join a third triple pattern.
Only the first two access paths are priced. A complete witness
exists for every anchor by construction.

The 4,392,570 anchors are generated probes on two overlapping
[YAGO projections](../system-yago-v1/) and the generated
[SP²Bench graph](../system-sp2-v1/). They have deterministic frequencies
and substantial overlap. The SP²Bench study uses bound internal
term IDs throughout, including possible blanks.
It is separate from the [official benchmark replay](../system-sp2-v1/README.md).

| Graph | Shape | Anchors | Active | Any overlap | Entire offer covered |
|---|---|---:|---:|---:|---:|
| Compact | Mirror | 299,694 | 34,863 | 34,339 | 9,266 |
| Compact | Next | 194,294 | 37,691 | 1,079 | 45 |
| Expanded | Mirror | 1,001,790 | 286,785 | 285,962 | 9,175 |
| Expanded | Next | 896,390 | 306,935 | 9,190 | 117 |
| SP²Bench | Mirror | 1,000,206 | 493,804 | 486,190 | 291,859 |
| SP²Bench | Next | 1,000,196 | 666,079 | 12 | 0 |

Active means at least one requested rank has a full opposite-order
substitution. Overlap counts anchors where a donor of any active
rank is already a requested native rank of the other lookup.
Complete coverage means this holds for all donors of at least one
active rank. These counts use the original two bound keys before
introducing the object wildcard. The distinct-object probe sharply
reduces this coincidence, especially on SP²Bench.

## A stronger read comparator changes the conclusion

Charge every purchased native frame once per query and 64 bytes
per call. A bypassed logical rank pays 22 bytes for the locator
and 64 for a separate lookup call. Rank fences and locator page
indexes are resident. No payload or locator is retained across
queries. Every scan uses common fixed 256 KiB stripes.

The fixed control uses both prescribed prefixes. The separate
control allows alternatives but executes the two lookups independently.
In these six cells that control ties its own direct-or-object plan.
The shared native alternative also permits one object scan to serve
both lookups or merge with neighboring ranks. The last column
additionally permits mapped alternate ranks and optimizes the storage
image subject to every request retaining this minimum.

| Graph | Shape | Fixed | Separate | Shared native | Shared with maps |
|---|---|---:|---:|---:|---:|
| Compact | Mirror | 551,511,202 | 535,638,475 | 314,796,599 | 313,976,225 |
| Compact | Next | 339,235,161 | 328,703,424 | 308,329,670 | 308,328,948 |
| Expanded | Mirror | 1,352,627,794 | 1,299,574,011 | 699,757,116 | 698,748,771 |
| Expanded | Next | 1,139,722,731 | 1,092,653,470 | 927,539,827 | 927,536,470 |
| SP²Bench | Mirror | 4,189,712,200 | 4,089,494,876 | 3,635,424,376 | 3,629,975,800 |
| SP²Bench | Next | 4,189,982,927 | 4,089,770,742 | 4,085,715,703 | 4,085,715,703 |

Extra savings from mapped routes are 0.144% to 0.261% of the shared
native cost on the same-object probes. On the distinct-object probes
they stay below 0.0004%. The charged plans use just 3, 71 and 0
locator lookups across their respective distinct-object workloads.
Many omitted payloads can be avoided simply by choosing the object
access path. Additional decoding, metadata or planning overhead could
eliminate the remaining gain.

## Storage at the pointwise floor

Each column below maximizes net bytes saved versus the two original
inline arrays for the same support and its own read minimum. Omitted
frames must have complete, native one-hop sources for future requests.
Any such future lookup can be answered but its read cost can be higher.
Every locator costs 22 bytes, including those beside retained ranks.
Additionally each active locator directory uses 40 bytes per 256
logical ranks. Compare the first and third cost columns to isolate
the effect of restoring the wildcard. The last column reports
omissions by the fully flexible arm and how many occur on ranks
requested by the original bound keys.

| Graph | Shape | Maps, fixed keys | Shared native | Shared with maps | Omitted / touched |
|---|---|---:|---:|---:|---:|
| Compact | Mirror | 10,236 | 53,381 | 44,785 | 79 / 79 |
| Compact | Next | −305 | 28,744 | 28,643 | 53 / 51 |
| Expanded | Mirror | 5,451 | 633,533 | 623,703 | 1,036 / 1,036 |
| Expanded | Next | −1,504 | 547,638 | 547,075 | 902 / 900 |
| SP²Bench | Mirror | 104,780 | 241,339 | 209,991 | 1,626 / 1,626 |
| SP²Bench | Next | 0 | 122,890 | 122,890 | 1,069 / 1,069 |

With fixed bound keys alone, the distinct-object YAGO arm pays
more storage for its best read cost than the unmapped inline image.
Activating the wildcard lets the same two graphs omit 51 and 900
**requested** ranks at the stronger read floor. The cheaper shared
native policy trades a small read penalty for more storage savings
on five rows and ties on the sixth. Here the executable target worth
testing first is the simpler scan-sharing policy.

### Mapping and call sensitivity

The original calculation charged locators alone. It reports 85
positive storage outcomes and eight losses in 116 cells.
Charging the per-role address pages changes seven rank or map
selections, leaving 79 positive cells and 14 losses. Both runs have
23 ties. For example, in the compact next-object fixed-key case
the first calculation saves 95 bytes and adding the directories
turns this into a loss of 305. The augmented audit reproduces all
116 original prices, read-plan hashes, branch histories and layouts.

At a fixed 64-byte native call price, changing only the lookup
charge from 86 to zero raises the extra read advantage over the
shared native comparator on expanded next-object from 3,357 to
28,144. Maintaining that stronger read optimum reduces net storage
savings from 547,075 to 517,803. At 256 bytes per call and 278 per
lookup, the same workload selects zero lookups and ties the direct
object alternative. A zero lookup debit is an ideal metadata cache.
No native frame cache is implied.

## Demand outside the paired workload

The [positive packet](../system-yago-v9/README.md) supplies 24 OPS and
24 SOP visits on each YAGO graph. Keeping them separate or taking
all 576 pairings gives **no read improvement** at call price 64 with
lookup price 0 or 86. The resulting reductions of 66,610 and 654,376
stored bytes are entirely outside the touched ranks. A single
independent request for every frame leaves zero omissions on all
three graphs under both prices.

The following [portfolios](portfolios.json) require one placement
for **every** query and price inside the column. All use the indexed model. The first
two columns combine both positive families. The third adds the
independent controls, including all singleton ranks.

| Graph | Cold pair $c=64,h=86$ | All five paired prices | Pairs and controls |
|---|---:|---:|---:|
| Compact | 27,792 | 26,650 | −1,610 |
| Expanded | 546,246 | 516,666 | −3,766 |
| SP²Bench | 119,016 | 112,422 | −12,346 |

Across all five paired prices the selected images omit 50, 855
and 1,060 payloads and every omitted rank is touched. Adding the
controls forces every payload back. Respectively 55, 113 and 503
optional locators are still needed beside native frames to achieve
every minimum, explaining the negative results. This sensitivity
limits any claim about unseen workloads.

## Verification and limits

The two independent input captures matched byte for byte. Across
all 116 cells the storage bound closed at the first cut for each
metadata policy. Seven cells include conditional wildcard clauses.
The most involved has 30,761 clauses. Conditional feasibility still
requires checking. A [tie example](../../../docs/pos-routing.md#why-the-condition-matters)
actually requires branching. An initial unit test incorrectly omitted
a redundant conditional implied by a mandatory donor. The corrected
test retains both clauses and checks the original costs.

On SP²Bench mirror at $(64,86)$ the flexible analysis visits 471,341
local vertices in total. Its largest local problem has 678 vertices.
The final storage graph has 7,012 vertices before two directory
activation bits. These are counts for the model, with no runtime
memory or scalability guarantee. The small independent audit examines
10,657 legal layouts for 317 probes on 161 instances. Exactly 3,302
layouts preserve all the minima of their instance.

For the two YAGO subsets a deterministic 24-line sample on each
graph yields 48 same-object anchors and 37 distinct-object anchors.
The other 11 source positions have only one distinct object for that
subject. [The direct and external checks](typed.json) match all
85 typed SELECT bags containing 10,259 rows and all 85 counts.
The sufficient projections retain 5,934 and 1,927 rows. Both original
and retained file hashes are recorded. The [sufficiency proof](../../vldb/yago_routing/README.md#independent-answer-check)
is specific to these positive BGPs. The selected storage layouts
have no deployed reader and this check does not execute those layouts.

The YAGO team at Télécom Paris publishes YAGO under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
The adapted YAGO evidence retains that license. Please cite
[Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The [SP²Bench generator](https://arxiv.org/abs/0806.4627) supplies
synthetic data.
