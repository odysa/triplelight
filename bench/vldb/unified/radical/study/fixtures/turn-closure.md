# Choosing cycle directions when writes share lines

The [reversible payload](turn-points.md) admits one independent
orientation per gap between successive sampled marks or per short
cycle. The [earlier experiment](../../results/staircase/turn-points.md)
used a uniform direction or a fixed parity rule. This note considers
the best direction of each group for one fixed interval of requests.

```text
Earlier   choose the same direction for every group, or use anchor parity

Here      fixed logical requests → exact private cost per gap ─┐
                                                            ├→ minimum cut
          changed packed slots → shared dirty-line nodes ─────┘       ↓
                                           tags ← selected gaps only
                                              ↓
                  restore ← finish ordered requests ← switch payload
```

## One return to the same state

Assume private decoded state and a fixed trace of logical operations
of the form π(i) or π⁻¹(i). Charge the same trace in the same order
for every physical assignment. Dependent probes are admissible when
they depend only on logical results, which are invariant. Exclude
physical cancellation, traversal policies that react to elapsed cost,
cache eviction and any possibility of removing requests after observing
the chosen state.

Start in Posting, enter an arbitrary tagged orientation and restore
Posting. Let X be the set of reversed groups. The tagged branch always
builds its tag map, even for the empty choice. Compare separately to
the untagged alternatives of staying in Posting or using Subject and
returning. For a group g, let L_g contain the **actual** 64-byte payload
lines changed by its reversal. Use the role of the argument to assign
each direct query to its source group's fields and each inverse query
to its target's incoming group. In particular, inverse at a mark
belongs to the preceding gap. The charged directions of both endpoint
probes depend on this one group.

**Theorem.** Under the nominal word and line model of the reversible
worker the cost of a tagged excursion is

```text
A − Σ_{g∈X} v_g + (16 + 128λ) |⋃_{g∈X} L_g|
```

where A is the complete empty tagged excursion and λ≥0 is the price
per byte of a newly invalidated line. Each v_g is the saving from
choosing the group alone before the dirty-line term. It can have
either sign. This identity covers both movements, the trace and
scratch bookkeeping. It excludes the cost of solving the optimization
problem, which is an additional separately charged step.

**Proof.** Mark positions, shortcut values and all column envelopes
are invariant. Each probe uses the fields of one group and those
fixed directories. The tag address for a marked terminal depends
only on its unchanged previous link. Thus each request charge is
a unary function of the group's choice. The same holds for finding
a group's owner during restoration. Its first unseen field is the
smallest source in the group, since the source sets partition the
slots independent of orientation. Its distance to the terminal mark
can change. Using a constant discovery charge would therefore be
wrong. Collecting the group, computing tags, testing visited bits
and writing every changed field fragment have unary or fixed costs.

Two groups can write to the same packed word, but their fields have
disjoint bit ranges. Whether a particular fragment changes therefore
depends only on its own group, including when it crosses a line or
changes only one of two fragments. The same fragments change on
restoration. There is one read of the dirty map per physical store.
Only the first such store per line causes a dirty-map write, eight
bytes on entry and eight on restoration. The line itself adds
64λ bytes in each direction. The new tag vector's initial fill
already touches all its lines. That charge belongs to A. Summing
proves the formula.

**Optimization.** Use a node of weight v_g for each group with
positive gain and a node of weight −(16+128λ) for every line.
Include implications g→l for l in L_g. Any selected group requires
each of its lines, and any optimal closure can remove unused lines.
A group with nonpositive gain may be omitted because removing it can
only reduce line cost. This is the classical
[maximum closure reduction](https://publications.polymtl.ca/6083/1/EP-R-75-60_Picard.pdf#page=7).
Connect the source to positive nodes and negative nodes to the sink
with their absolute weights. Give each implication capacity strictly
above total positive weight. A finite optimum avoids cutting any
implication. The cut subtracts precisely the retained gain from total
positive weight. Source reachability in the final residual network
gives the inclusion-minimal optimum, even under ties. Every minimum
cut has a residual-closed source side containing those reachable
vertices. The reachable set itself attains the optimum.

Every slot can straddle at most two lines. There are at most 2N
distinct group-to-line incidences. The reduction uses O(N) nodes
and arcs and one maximum-flow computation. Per-group gains can be
formed in O(hN+Q) time by accumulating the Q query multiplicities
and simulating both orientations of each group. The stride h is 16.
An executable still has to charge this work and its memory before
claiming any net gain. The classic reduction supplies the solver.
The separate claim here is that the measured order-sensitive
restoration and shared packed-word updates induce exactly that graph.

A two-group example shows why independent testing can fail. Give
each group 96 bytes of private gain and both the same one line at
price 144. Each alone loses 48, whereas both together save 48.
With gains 72 each, taking neither is the least optimum.

### Prices and limits

The least optimum shrinks monotonically when the line penalties
increase with all private gains fixed. Write F_a(S) for the objective
at price vector a excluding its constant. For elementwise a≤b,

```text
F_a(S) + F_b(T) ≥ F_a(S∪T) + F_b(S∩T).
```

Apply ordinary submodularity of the covered-line cost at a. The
additional price b−a on T dominates that on S∩T by monotonicity.
Private gains cancel. For optima S and T the inequality must be
tight. The intersection is optimal at b. Taking T to be the least
optimum yields T⊆S. There are at most as many strict changes as
groups. Uniform modes and optimization charges are outside this
nestedness statement.

A hard line constraint is different. With disjoint groups touching
one and two lines respectively, let their gains be one and three.
Under a one-line cap only the first is beneficial and feasible.
No nonnegative scalar price exposes that singleton as an optimum.
Whenever the first can break even, the other is strictly profitable.

## When the boundary orientations differ

Here consider a more general **layout problem**. Fix arbitrary initial
and final group directions and choose one intermediate assignment.
Charge a nonnegative unary table per group plus one for every distinct
dirty payload line at each move. These unary tables are supplied
inputs. The following hardness result does not assert that the exact
measured traces of the Rust worker synthesize every such table.

After complementing variables that start reversed, all groups start
at zero. On a given line let X be the groups ending at zero and Y
those ending at one. With no moving groups the fee is twice an OR of
positive literals. With all moving groups the fee is an OR of
positives plus an OR of negatives. Both are submodular and admit a
cut representation. With a single mover and stationary groups the
fee is one plus an OR of the stationary bits. But with one stationary
x and two movers y,z the fee is

```text
1 + [x=1 or y≠z].
```

Fix z=1. The four charges at (x,y) = 00,01,10,11 are 2,1,2,2,
violating the binary submodularity inequality. Fixing z=0 reverses
the interaction sign. No one choice of literal polarity fixes both
restrictions. See [Kolmogorov and Zabih on graph representability](https://www.cs.cornell.edu/~rdz/Papers/KZ-PAMI04.pdf#page=7).
Failure of a cut representation alone would not imply hardness.

**Theorem.** With the supplied unary tables, this differing-boundary
problem is NP-hard already for short cycles of at most six slots,
at most three nontrivial cycles meeting each line and equal unit
line prices in both moves.

**Reduction.** Start with [maximum cut on cubic graphs](https://par.cse.nsysu.edu.tw/resource/paper/2016/160607/Some%20APX-completeness%20results%20for%20cubic%20graphs.pdf).
Create one mover Yᵤ per vertex u. For each edge uv create two
independent gadgets for desired pairs (a,b)=(0,1),(1,0). In one
gadget put a stationary variable x on its own private line and on
two further lines. One further line contains x, Yᵤ and a fresh mover
pᵤ. The other contains x, Yᵥ and a fresh mover pᵥ. Give each p two
private lines and penalty two when it disobeys its desired bit a or b.
Each pin necessarily obeys because its private lines always cost a
total of two, and the shared line could improve by at most one
through disobedience.

Give x a unary cost of three at zero and zero at one. Together with
its private line this costs three at zero and two at one. At x=1 the
gadget thus costs ten, comprising two for x, four for the shared lines
and four for the pins' private lines. At x=0 it costs eleven minus
the number of matched desired endpoints. Minimizing over x saves
exactly one below ten when **both** match. The paired gadgets
therefore contribute 20−[Yᵤ≠Yᵥ]. The optimum is 20 times the edge
count minus the maximum cut.

To realize these incidences, assign a separate source slot on each
line to each incident group. Connect the slots of each group in a
single cycle. Vertex cycles have length six by cubicity. Pin and
stationary cycles have length three. All remaining slots are fixed
points. Each reversed nontrivial cycle changes every one of its
assigned fields. Use wholly contained fields so no incidental line
is touched. For asymptotics use lines fitting eight whole slot fields
in a growing word model. The executable finite checks place actual
fields on 64-byte lines and pad out their last line. A fixed 32-bit
slot ceiling alone cannot state asymptotic hardness. Every such
permutation is an RDF point image by the distinct-subject,
distinct-label construction in the [representation theorem](turn-points.md).

## Checks

[The standalone check](turn_closure.py) compares the least cut with all
choices on 28,672 ordinary instances, including empty neighborhoods,
ties and shared lines. It checks each gadget by enumeration and
constructs concrete permutations for K₄, K₃,₃, the cube and Petersen's
graph. Across all 1,360 assignments of their vertex bits it verifies
the dirty-line union and exact objective, with predicted optima
116, 171, 228 and 288.

```sh
python3 -B study/fixtures/turn_closure.py | cmp - results/staircase/turn-closure.txt
```
