# Paying for adaptive search by measured packed reads

This is a separate structural test registered 2026-12-21 21:49 UTC,
before observing either panel on the five training inputs. The
[fixed primary campaign](README.md) stays on its own source pin.
The two additional schedules use the same immutable images, queries,
limits, scalar trace and full product checks. Both start with a
forward tie. There is no fitted coefficient or selectivity cutoff.

```text
Before   demand → one head on both available sides → contact test

After    demand → consume equal paid credit on both sides when unresolved
                    ↳ advance one side whose credit is zero → contact test
                    ↳ leave the actual byte charge on that cursor
           credit   advances a complete grammar head
           sliced   advances a resumable part of one head
```

The [paid scheduler](../../../reach/ordered/paired/cursor.rs) optimizes
a particular cost. Every packed read in an expansion, including each
repeat of a base value, word or cross-word fragment, contributes to W.
Signature lookup, membership tables, CPU, sorting, output, allocation,
cache misses and image validation remain separate costs. A lower W
can still mean slower execution.

## Why reusing credit is safe

Fix the immutable image, the orientation, one endpoint class per cursor
and the order of its deterministic physical work. A cursor can have
zero-cost steps. The work of advancing it depends only on its own prefix.
A paired contact check, a lookup into a peer queue and other state
operations never initiate a packed read. Each certified shortest
decision is an upward-closed predicate of two cursor prefixes by the
[distance proof](../paired.md#why-the-stopping-test-works). An incomplete
head remains at the queue front and can expose only already discovered
successors. Thus the known radius remains valid through interruptions.
Every earlier expansion is complete, no later expansion has begun, and
every newly offered bridge has the same parent and depth as in an
uninterrupted traversal. On restart the search probes prior discoveries
before it continues. A shorter chain cannot be hidden by a change of
partner. Both policies return exact shortest witnesses.

For each prefix of the class-pair schedule define OPT to be the least
sum of packed expansion bytes over one prefix per cursor jointly
certifying every pair seen so far. It uses the same tape granularity,
same evidence and same sorted signatures. It may choose for free where
to stop each cursor. It cannot reorder the transitions of one tape,
use an external reachability index or ignore the shortest criterion.
It has no online memory limit. The comparison applies to completed
admitted executions only.

Let xᵢ be the physical cost so far and eᵢ its unused credit. Initialize
both to zero. On a terminal pair do nothing. Otherwise subtract
d = min(eᵢ,eⱼ) from both credits and add d to a common counter D.
Advance a zero-credit side, placing its actual atom cost in that
side's credit. Immediately repeat the terminal check. A free step
makes physical progress even when D is unchanged. A side with positive
credit cannot advance again until its credit is depleted, even on
another pair.

**Claim.** At every request boundary let E = Σ eᵢ, Mᵢ be the largest
completed atom on cursor i (zero before any work), and A = Σ Mᵢ.
Then

```
W = 2D + E,    D ≤ OPT,    E ≤ A,    W ≤ 2 OPT + A.
```

Every physical step increases both xᵢ and eᵢ equally. Each simultaneous
subtraction increases Σ(xᵢ−eᵢ) by 2d. At a positive subtraction the
current pair is unresolved, so a feasible offline vector has a strictly
longer prefix on at least one of its two coordinates. Write yᵢ for that
coordinate's offline cost. Then yᵢ ≥ xᵢ, allowing free steps. The
deficit max(0, yᵢ−(xᵢ−eᵢ)) is at least eᵢ ≥ d. Its drop pays d.
No other deficit increases. The initial deficit sum is the offline
price. The argument holds for every feasible vector, proving the
bound on D. Finally each credit is covered by one atom of its own
cursor. The additive payment is once per retained cursor, even when
many demands touch it. For shared mandatory setup S the total also
satisfies S+W ≤ 2(S+OPT) + max(0,E−S).

This is an adaptation of the simultaneous charging idea in
[Koufogiannakis and Young, Algorithm 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf#page=8).
The extra inventory concerns indivisible work with cost revealed at
completion and surplus retained across class-pair changes. There is
no priority claim for the two-coordinate covering argument.

## Interrupting a single head

The [sliced reader](../../../reach/ordered/steps.rs) accepts a validated
ordinary reverse incidence map, with implicit single-label receiver
groups and unfolded unstrided subject intervals. It requires S, H,
token and distinct-label counts each at most 2³²−1. Other layouts
use whole-head credit and report zero for the sliced flag. The
campaign requires actual sliced activation on every tested image.

The local lookup pauses after a binary-search probe, including the
upper-bound search. The active [stabbing traversal](../../../spans/point.rs)
resumes along the same parent links or a left-first DFS with a bounded
stack. A midpoint tree on H ≤ 2³²−1 elements has at most 32 levels.
Store each pending pair of endpoints as two u32. Reverse traversal
pauses after each lower-bound jump and after each individual inverse
posting. The step state is charged only to cursors which start a head.
Completing a sliced head enumerates exactly the same ordered offers and
the same packed reads as the whole-head operation. Thus every feasible
whole-head vector is feasible at the same price on sliced prefixes.
The converse can fail.

Each column access charges its eight-byte base and at most two eight-byte
data words. A bounded binary search takes at most 32 probes. The
16-step sampled inverse reads at most 16 marks, 16 permutation values,
one rank prefix and one sampled predecessor. Resolving one local slot
thus takes at most 34+32 column accesses. A terminal step adds one
object ID, at most 32 probes into subjects, a subject equality check
and at most 32 lookups to begin the interval traversal. The largest
bound is (66+1+32+1+32) × 24 = **3,168 bytes**. With that same unit
a singleton window takes at most 68 accesses, a point visit five,
and skipping to a support change at most 2×32+2+1+32. The transpose
takes at most two to initialize, 34 for a comparison and jump, or
33 per posting. These are bounds on the measured logical index reads.
They do not cover expansion of the caller's path buffer or a CPU
preemption guarantee.

## Exact controls and limits

A lower bound in the hidden-cost model explains the additive term.
Suppose either of two first atoms alone certifies a request, each
with an unrevealed cost. Present the identical visible information
for costs (1,M) and (M,1). A deterministic choice has a realization
costing M against OPT=1. The excess over 2 OPT is M−2. A randomized
first choice incurs expected cost (M+1)/2 under the uniform mixture.
Replicating disjoint requests repeats the obstruction when arbitrary
request subsets are allowed. This is a bound for unknown indivisible
costs. An implementation allowed to examine extra metadata, predict
individual word costs or interrupt a step can escape that assumption.
The following RDF inputs illustrate the fixed rule's actual behavior.
Their entire physical headers are not asserted to be indistinguishable.

The [oracle tests](../../../reach/ordered/paired/tests/credits.rs) replay
every possible left coordinate on each three-vertex graph, then take
the maximum necessary right prefix for each column. A nondecreasing
right cost makes this the exact minimum for the chosen left vector.
An incumbent discards partial choices whose cost and already required
right costs cannot improve it. Unlike the scheduled solver this audit
materializes every tiny prefix and its full visited set. The input
contains all 512 edge subsets, fixed other-predicate noise, and a
repeated weighted ID on each side. Results from the checked release
tests are summed in bytes.

| Granularity | Σ OPT | Σ W | Σ D | Σ E | Σ A | Cases with W > 2 OPT | Largest excess |
|---|---:|---:|---:|---:|---:|---:|---:|
| Whole | 191,312 | 526,768 | 13,616 | 499,536 | 515,424 | 371 | 1,888 |
| Sliced | 176,824 | 353,952 | 130,960 | 92,032 | 148,136 | 246 | 272 |

Both credit inequalities held on all inputs. The additive term remains
necessary even for this much smaller slice size. Additional tests
compare the complete ordered transitions, probe and jump counts,
and all nominal packed read totals in both directions, including empty
heads, crossed and nested cases and a fallback image.

### A heavy first expansion

For n ≥ 1 let x=4n+4, t=x+1. Both graphs have the two-hop answer
0→x→t, exactly n+2 p-edges, and one p-edge incident at each queried
end in its requested direction. The forward-heavy graph has all
subjects 0 through n pointing to x, plus nested other-predicate
intervals [x−d,x] for d=1 through n, each with a separate label.
Expanding the first forward head enumerates at least n additional
rules at x. The reverse route reaches the source through a single
posting. Swapping the skew, use all even subjects 0 through 2n
pointing to x, with intervening odd subjects on another predicate.
The first reverse expansion pays n+1 postings.

The two distinct singleton seeds have no direct hit. At one complete
expansion either side discovers the other seed. For slices, the
minimum is the smaller price through the first such offer on either
side. Before this offer both heads are still incomplete, so f=r=0.
A contact away from both seeds has cost at least two transitions and
cannot certify the distance then. This argument gives **exact**
optima without treating either observed adaptive run as its own
oracle. The initial signatures and vocabulary lookup cost S are
separate and identical on the two schedules within each row.

| Heavy side | n | S | Whole OPT | Whole W | Whole A | Sliced OPT | Sliced W | Sliced E | Sliced A |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Forward | 1 | 368 | 96 | 240 | 240 | 96 | 240 | 80 | 160 |
| Forward | 16 | 648 | 96 | 1,072 | 1,072 | 96 | 336 | 176 | 256 |
| Forward | 64 | 832 | 96 | 3,472 | 3,472 | 96 | 400 | 240 | 320 |
| Forward | 256 | 1,024 | 96 | 13,224 | 13,224 | 96 | 472 | 312 | 392 |
| Reverse | 1 | 432 | 96 | 192 | 192 | 80 | 272 | 144 | 192 |
| Reverse | 16 | 680 | 288 | 288 | 288 | 80 | 176 | 48 | 160 |
| Reverse | 64 | 928 | 416 | 416 | 416 | 80 | 224 | 96 | 208 |
| Reverse | 256 | 1,152 | 520 | 520 | 520 | 80 | 256 | 128 | 240 |

Whole E equals W in all these one-demand examples. The reverse-heavy
n=1 case is a direct regression from slicing even in paid bytes.
A small additive bound and a lower realized ratio are distinct.

## Separate five-input protocol

The primary ledger must come from
`64fab9500f832d57762955d511cfdfacdd0d7919`. This supplement pins it
by SHA-256, regenerates all independent oracles and small images and
requires identical images. Search order is credit then sliced, each
with the scalar trace then full witness output. Check every answer,
charge and edge as in the primary. No observed outcome can change
the granularity. The exact tiny controls above do not give an exact
optimum for larger cases. Use D as a lower bound and the smallest
observed feasible cost as an upper bound, including the whole-head
schedules on the sliced run.

Compile as in the [primary instructions](README.md), using this
supplement's own source tree and a separate output directory.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --cfg 'feature="footprint"' --test study/paired.rs -o "$OUT/credit-tests"
"$OUT/credit-tests" --test-threads=1 --show-output
cd study/fixtures/head_pairs
HEAD_EXE="$OUT/paired" HEAD_ORACLE="$OUT/oracle" python3 -B -m unittest test_campaign.py
nice -n19 python3 -B credit.py "$OUT/extra.jsonl" "$PRIMARY" \
  --exe "$OUT/paired" --oracle "$OUT/oracle" --image "$ARCHIVED" \
  --sources "$SOURCE" --packets "$PACKETS"
python3 -B credit.py "$OUT/extra.jsonl" "$PRIMARY"
```
