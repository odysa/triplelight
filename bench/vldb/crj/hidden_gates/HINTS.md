# Which engine observations change the hidden-gate bound?

This is a sensitivity check for the [incident-list game](PROBES.md).
It uses the same negative demands, labeled degrees and public graph
family, with integer 0 ≤ b ≤ n free planning inspections. The query
must still supply checked evidence. The experiments vary **information**
and **permitted evidence** separately.

| Change | Consequence on these fixtures |
| --- | --- |
| Exact weak component sizes on the original graphs | Select the jointly optimal side for free |
| All ordinary V5 prefix profiles on the smallest fixture | Reveal one of two alternative splices |
| The same profiles after relabeling and padding | Reveal no splice, even with V6 planning enabled |
| One negative hub proof usable inside other searches | Bound the tuned randomized excess by 1/2 |

Run the independent controls with

```sh
python3 -B -W error -m unittest bench.vldb.crj.hidden_gates.test_hints
```

## What can a planner see?

[Snapshot::prefix_profile](../../../../crates/triplelight-core/src/storage.rs)
permits optional layout metadata without reading data blocks. The
[weighted rectangle](../../../../crates/triplelight-exec/src/path/crj/rectangle/weighted.rs)
consults predicate profiles. This experiment gives the planner *more*,
including full-key profiles for every retained order. It assumes one
predicate, a fixed positive ID assignment and unprojected, immutable
triple indexes. The [profile implementation](../../../../crates/triplelight-storage/src/disk_index/profile.rs)
uses last-key fences, counts and physical lengths. For an ordinary
nonprojected layout the local bytes equal the span of the relevant
blocks, with zero references and no sampling.

This concession does not include arbitrary exact counts, seeks, scans
or resident frame queries. For example, an exact SOP count at (s,o)
can test the edge itself here. The degree table gives only oriented
list lengths. None of the planning observations can replace a delivery.

### Two genuine leaks

In the original f=(n=2,h=1,L=7) family, the source and target weak
components have sizes (10,15) on the ordinary graph and (16,4) on
either alternative. The target component is a path with (L+1)/2
vertices on alternatives and is strictly larger on the ordinary
graph for every parameter choice. Thus its size alone selects the
correct orientation. A checked weak component separation could even
settle the demands directly if allowed as evidence. Different strong
components alone do not imply a negative reachability answer.

The tiny fixture has 34 rows. A single V5 PSO block ends in (p,38,39)
on the ordinary graph and alternative 1 but in (p,38,21) on alternative
2. The full-key profile for (p,38,39) gives row bounds (1,1) versus
(0,0). V5 has the same lengths and fences on the first two graphs in
both sort directions. With no free inspections this leaves a two-input
problem. A reverse test costs the ordinary graph an excess of 1/19.
Testing gate 1 first costs alternative 1 an excess of 9/7. The first
different delivery must occur in one of these two ways. Balancing them
gives a randomized ratio of 187/178, down from 11/9. With one inspection
the planner can inspect gate 1 and attain one instead of 194/185.
Every strategy still completes the selected proof. These conclusions
about unpadded lengths are for V5 only.

## A layout with identical profile inputs

The [fixture builder](hints.py) chooses IDs once for the whole public
family. Add a fresh source R and a fresh sink Q. Join R to Q and to
all forward sources and their decoys. Join t and all private reverse
decoy sinks to Q. Every filler below adds a path R → filler → Q.
Neither orientation of a demanded traversal can use any of these edges.
All vertices now lie in one weak component. Even the graph union over
all alternatives is acyclic. There exists one common topological order
putting every source before t. An implementation-specific SCC numbering
or a reachability index may still say more.

For each destination swap, give the two changing subjects a private
group of IDs and the two changing objects another. On the affected
sort side each label has one row. Leave ordinary labels in their
relative order first, then place the groups, then R and Q. With k
preceding rows on that side insert 256 + ((64−k) mod 256) fillers
before the group, one more between its two labels, and at least 256
after it before any other group. A following group's leading fillers
satisfy the latter condition. Each filler contributes one preceding
row in either direction since R and Q sort last.

```text
                             0-based position in a 256-row block
                                63   64   65   66   67
ordinary opposite IDs            g    a    g    b    g
alternative opposite IDs         g    b    g    a    g
```

The guard g is Q when sorting by subject and R when sorting by object.
Each block can change for at most one alternative. A probe revealing a
whole **single logical block** therefore eliminates at most one alternative
along the ordinary transcript. Conversely one such probe can test any
chosen gate. The same b-inspection optimum applies if one may mix such
block observations with incident-list observations. This statement
excludes automatic disclosures of unchecked neighboring blocks during
paid events. It is a unit of planning information, irrespective of I/O.

### Why lengths agree

* For a single predicate the six lexical orders reduce to the two
  sequences checked. The constant predicate lane is unchanged. The
  leading endpoint sequence is identical. The changing later lane has
  the same multiset, first and last values. This preserves the sorted
  first-lane deltas, every minimum, the span before and after tag
  rotation, and every [V5 packing width](../../../../crates/triplelight-storage/src/block_codec/mod.rs).
* For [V6](../../../../crates/triplelight-storage/src/block_codec/adaptive.rs)
  the first 49 samples, endpoint-based sorted flag and constant
  lane checks agree. The multiset of ordered adjacent pairs is identical,
  so the gap histogram, backward steps, restart counts and candidate
  lengths agree. Dictionary cardinality, offsets' width and code width
  also agree. Thus the choice of baseline, dictionary or gaps and its
  encoded length agree under each of Gap, Dictionary and All.
* Block counts, row counts, exact last keys and lengths coincide.
  Consequently every profile query sees identical inputs. This is a
  sufficient-statistics check against the referenced algorithms.
  The Python tests do not run the Rust writer. Packed values, dictionary
  order and restart records may differ. [Directory checksums](../../../../crates/triplelight-storage/src/disk_index/mod.rs)
  and other raw bytes are excluded. No claim extends to projected or
  shared physical blocks, multi-predicate layouts, automatic ID selection,
  or the cost of the considerable filler space.

The tests also compare every demanded event modulo the ID map, independent
offline cuts and the original randomized schedules. The (2,1,7) control
grows from 34 to 8,292 edges. This deliberately expensive layout
serves only to test information leakage.

## Reusing negative evidence

The second change leaves metadata fixed. Permit exactly one extra rule.
A paid closed set containing the common hub and excluding t lets a later
forward cursor skip that hub while it still processes its private branch.
The [replay](hub.py) reconstructs this set from posting receipts through
list ends. A missing receipt or a reachable goal rejects the proof.
Evidence is specific to this target and active graph.

This rule differs from closing the **entire** remaining frontier in
[CRJ residual search](../../../../crates/triplelight-exec/src/path/crj/search.rs).
When the second root reaches the hub, its private branch is still open.
The engine already has a related mechanism in [fixed-endpoint Membership](../../../../crates/triplelight-exec/src/path/mod.rs),
whose DFS memoizes negative verdicts. That execution path has separate
eligibility, ordering, sink skipping and memory accounting. No timing,
new engine policy or general CRJ competitiveness claim follows.

### Bounds with hub pruning

Write m=n−b, V=C+8n, G=C+6 and Dᵣ as in [the game](PROBES.md).
If m=0 the value is one. Otherwise put

    w₀ = 0,  wᵢ = C+6i for i ≥ 1,  Wⱼ = ∑ᵢ₌₁…ⱼ wᵢ = Cj+3j(j+1).

The first forward gate still costs G deliveries. By then all hub sink
ends have been paid. Each later gate needs six new private events. Each
gate still needs two more deliveries to finish on the ordinary graph.
Thus a pruned all-forward proof costs V on that graph and V+L+1 on
alternatives. The reverse optima are unchanged. A schedule attaining
the bound pays each cell once, so both coordinates have the same cost.

Fix the ordinary run and let r count reached reverse splices clipped
to m. The ordinary excess is at least Dᵣ/V. At least m−r alternatives
evade every inspection and reverse splice. The i-th of their forward
gates requires at least wᵢ distinct cells, including its differing
return. Completing reverse then costs L more. An all-forward proof
also costs at least L+wᵢ. Testing b of the last alternatives, reverse
through Dᵣ and then the other m−r gates attains the resulting exact
deterministic bound

    1 + minᵣ max(Dᵣ/V, wₘ₋ᵣ/L).

For randomization take A=Dₘ/V and B=Wₘ/(nL). Use r=m with probability
B/(A+B). Otherwise use r=0 with one random cyclic order assigning the
first b positions to free inspections. This yields 1+AB/(A+B).
It is exact for m=1 or DₘG ≥ 4Wₘ. Indeed every fixed ordinary run
then satisfies

    Dᵣ/Dₘ + Wₘ₋ᵣ/Wₘ ≥ 1.

For interior r use Dₘ−Dᵣ=4(m−r) and Wⱼ≥jG. The endpoints attain
equality. Taking expectations bounds the ordinary excess divided by
A plus mean alternative excess divided by B from below by one. No
adversarial choice depends on the random draw.

Since Dₘ<L and Wₘ<mV, the randomized excess is below √(m/n)/2.
For fixed n,b and growing h, choose odd L near C√(m/n). The exact
condition eventually holds and the excess tends to this bound. The
deterministic excess tends to one with separate tuning L near C.
Thus the order √n obstruction relies on repeated charged deliveries.

### Controls and limitations

| n, h, L, b | Private randomized | Hub randomized |
| --- | ---: | ---: |
| 2, 1, 7, 1 | 194/185 | 194/185 |
| 3, 2, 19, 1 | 709/566 | 1917/1553 |
| 5, 7, 85, 2 | 3217/2587 | 2827/2422 |

With (2,1,7,0) the two-action policy loses. Its ratio 323/263 exceeds
1241/1016. Use weights (105,70,841)/1016 on r=0,1,2 and test gate 2
first at r=0. The matching input prior (855,21,140)/1016 covers both
forward orders and both positive reverse depths. These four actions
suffice as lower-bound controls by the preceding ordinary-run argument
applied to the actual order of unexposed gates. The final n=100 test
evaluates formulas only. It builds no large graph.

The [general rank solver](RANKS.md) computes the exact mixture for
every finite hub fixture, including the counterexample.
