# Ordering paired endpoint searches under a memory allowance

The stronger external rule attains the deterministic factor two
lower bound. The [Rust and independent tests](clock-tests.md)
separate optimality in the model from behavior on a grammar image.

A request for one source class and one target class advances two
deterministic search clocks. The common grammar is immutable. Changing
the partner order on a clock can change its work. Keeping both partner
orders fixed gives freedom to change *when* each clock is resident.

```text
Fixed banks     every signature → every cursor → first-to-last residency
                                             → sort-free source-major hits
Ordered calls   grouped signatures → lazy cursor allocations at first use
                    ┌── next common corner ──┐
                    └── extend one prefix ←──┘
                last use → release working state, keep proof if requested
                         → emit source-major class hits
```

The [experimental Rust implementation](../../../reach/ordered/paired/lifetime.rs)
uses the same physical grammar, reader, tie breaks and paired stopping
conditions as the [earlier solver](README.md). The following analysis
is about the *logical charge* to queries. Queue service costs, cache
behavior, allocator overheads and process peaks are distinct metrics.

## Model and transport lemma

The demand is the full product of m positive source classes and n
positive target classes, with m,n ≥ 1. A class may have no graph edges.
Group equal-signature occurrences as in the original operator. The
multiplicity of a positive class cell is the product of its two checked
weight sums. Keep zero-length and positive property paths distinct.
A zero-transition intersection in this head graph spells one RDF edge.

Every admissible order visits each pair (i,j) exactly once, in increasing
j on every row i and increasing i on every column j. Equivalently, each
cell follows its upper and left neighbors. A clock stores its discovered
heads, FIFO position, predecessors, pending reader and unspent credit.
The two states immediately before (i,j) depend only on the left and
upper neighbors' outputs. This yields an induction on i+j. All successful
orders give the same two input states to every cell, hence the same
physical lookups within that cell, output states, winning meeting,
length, witness IDs and multiplicity. The same proof covers either
passive direction, two active directions, charged whole heads, sliced
heads and individually funded packed reads. No statistical independence
is required. Even correlated profiles are allowed.

Disjoint pair calls commute. Their common observer tallies nominal reads,
but neither decision can consult a mutable cache or another endpoint's
state. Accumulated service, expansion work, residuals and arithmetic agree.
The global address sequence and cache misses need not agree. Store the
winning meetings by their canonical pair key, hence no output permutation
is visible. Arithmetic or allocation failure can occur after different
prefixes. No partial result is committed. Interruption, recomputation,
evicting a live clock, changing partner orders, and decisions based on
global cache state fall outside the lemma.

For each row write aᵢ(j) for the cumulative charged capacity just after
its j-th request and before any release. For columns use bⱼ(i). Values
start at zero and never decrease up to and including the last request.
At the last call, pay both increments together *before* either release.
Then row i holds only Aᵢ with 0 ≤ Aᵢ ≤ aᵢ(n), forever. Column j similarly
holds Bⱼ ≤ bⱼ(m). These terminal fees cover retained output, including
all needed predecessors. Persistent per-cell output can be assigned to
its row's cumulative capacity and final retention. Any terminal conversion
workspace is admissible if included in the last charge before release.

Let OPT minimize peak charged memory over all admissible orders. Let
Δ be the largest joint increment

```text
g(i,j) = aᵢ(j) − aᵢ(j−1) + bⱼ(i) − bⱼ(i−1).
```

Every order pays each g, so Δ ≤ OPT. Fixed setup F is independent of
the order and excluded from OPT and Δ. Add F once to any total peak.

## A sharp online theorem

**Theorem.** With no knowledge of future charges the [frontier
rule](../../../reach/ordered/paired/lifetime/online.rs) uses at most
2 OPT + Δ ≤ 3 OPT. For this rule equality is possible for every
Δ/OPT = 1/L with integer L ≥ 1, including the factor three endpoint.

Let x be the first unfinished row and y the first unfinished column.
Outside the already finished rows and columns, serve only prefixes
of row x and column y. Their corner is (x,y). If unserved, process
that corner first. It is the unique next prerequisite of both arms.
If a row closes, the new active row has at most its corner served,
because other previously served unfinished cells were all on the
current column. Column closure is symmetric. If a corner lies on the
last row or column, serving it immediately closes at least one clock.
This process visits each pair exactly once, preserving both orders.

At a served corner, let row x have advanced through column ℓ and column
y through row k. Other unfinished rows i>x have advanced to uᵢ in
{y−1,y}. Other unfinished columns j>y have advanced to vⱼ in {x−1,x}.
Define three nonnegative amounts using only information already paid.

```text
D = aₓ(y) + bᵧ(x)
R = sum(i<x) Aᵢ + aₓ(ℓ) − aₓ(y) + sum(j>y) bⱼ(vⱼ)
C = sum(j<y) Bⱼ + bᵧ(k) − bᵧ(x) + sum(i>x) aᵢ(uᵢ)
```

The total bill is D+R+C. Extend the row by one pair if R ≤ C,
otherwise extend the column by one pair. In particular a tie chooses
the row. The selected arm gets both newly incurred increments. The
other arm is unchanged until promotion. An unserved corner has no
growth beyond it on either arm. At that instant D can be taken to
contain the two clocks' current fees. Serving the forced corner
changes only D, including activation of any previously unseen clock.

**Lower bound at every serviced frontier.** Consider the offline
optimum just before its first release among row x and column y.
If it finishes x first, earlier rows have all finished and pay their
terminal retentions. Row x has reached capacity aₓ(n). Column y is
still present with at least bᵧ(x). Every j>y is also present at
capacity at least bⱼ(x) ≥ bⱼ(vⱼ). This pays D+R. It need not pay
the parts of column y beyond its corner or the earlier column
retentions. If it finishes y first, it pays D+C by the symmetric
argument. A simultaneous release is possible only at the final cell.
Consequently

```text
D + min(R,C) ≤ OPT.
```

The statement even holds immediately after charging a cell and before
discarding a completed clock. It does not require the offline order to
have followed the same frontier, or even to be a strip schedule.

**Promotion invariant.** Both arms stay at most OPT+Δ. They start
empty. An ordinary extension starts from an arm whose value plus D
is at most OPT, then adds at most Δ. At the last column of row x,
retire that row after paying both increments. On promotion, row x+1
has no post-corner excess. R removes the old row's excess and gains
its terminal retention Aₓ. Its net increase from this reclassification
is at most aₓ(y), since Aₓ ≤ aₓ(n). Hence the new R is at most its
value *before* choosing that arm plus Δ plus D, at most OPT+Δ.
The new C loses the promoted row's old tail contribution and its
column excess can only decrease as the baseline advances. This also
holds if the new corner had already been served by that column.
If the retirement was forced by the corner itself at y=n, R now
contains only completed row retentions and is bounded by the final
bill, at most OPT. The column case is identical after switching axes.
A final simultaneous release leaves only retentions. This proves the
invariant, including partial arms and consecutive forced corners.

The pre-release peak is D+min(R,C)+max(R,C). Combining the lower
bound and invariant gives 2 OPT + Δ. In particular there is no second
increment penalty at a retirement. All releases weakly reduce memory.

**Equality for the rule.** Choose m=n=L+2. All row capacities are
zero. Set b₁(i)=δ min(i−1,L) and bⱼ(i)=δ for every j>1 from first
use. Retentions vanish. A column sweep pays Lδ, which is necessary
for the first column alone. Δ=δ. The first corner is free. Row-first
ties alternately activate a new column and raise the first column's
charge by δ. At R=C=Lδ the row activates the last column. Before its
release, total memory reaches (2L+1)δ.

**Lower bound for deterministic scheduling without advance prices.**
On a 2×2 product present a zero-cost first corner. If a rule chooses
the row next, let rows be free and columns have successive capacities
(0,1) and (1,1). The last two partners now overlap and the bill
reaches two. The column sweep costs one. Mirror the construction if
the rule chooses the column. Thus no deterministic rule seeing only
past charges can guarantee a factor below two on these profiles.
This argument is about the information model. The factor three is
sharp for the stated tie rule, with no claim of minimax optimality.

## The optimal deterministic online factor

The stronger rule below arose from independently checking the preceding
bound. The companion proof and separate verifier are in
`docs/crj-lifetime-balance.md` in the combined research tree.
The implementation exposes both variants so that the comparison
does not conflate a change of policy with a change of representation.

**Theorem.** Keep the same two-prefix frontier. At every served
corner omit the two frontier clocks from the decision. Compare

```text
S = sum(i<x) Aᵢ + sum(j>y) bⱼ(vⱼ)
T = sum(j<y) Bⱼ + sum(i>x) aᵢ(uᵢ).
```

If S ≤ T, extend the row. Otherwise extend the column. The
[external rule](online.py) guarantees at most 2 OPT. The 2×2
indistinguishability example above makes this best possible for
deterministic rules that receive no information about future charges.

**Proof.** Keep D,R,C from the preceding argument for analysis only.
In particular D+min(R,C) ≤ OPT still holds. We show the stronger
promotion invariant R,C ≤ OPT.

Consider a row extension from (x,y) to the next cell (x,j) with j>y.
Write h for the increase in column j and a for the new capacity of row x.
We claim S+a+h ≤ OPT, using S just before the extension.

* If the optimum completes x before y, then immediately before that
  row release it pays all earlier row retentions, at least a for x,
  and the fees of all columns beyond y through row x. These cover S
  and the additional h. Those columns cannot close before y.
* Otherwise take the later in the optimal order of finishing y and
  executing (x,j). Observe just after that event's increments and
  before its refunds. Row x is still present because it could only
  finish at or after both events. All later rows are also present and
  have advanced at least through y. Earlier columns have retired.
  Consequently the optimum already pays T as measured at the online
  decision. Separately it pays at least a for x. It pays at least h
  for column j because j cannot retire before y or before (x,j).
  Thus S+a+h ≤ T+a+h ≤ OPT.

Immediately after charging that pair, R=S+a+h−aₓ(y), so R+aₓ(y)
is bounded by OPT. Even after the possible row release, at most
aₓ(y) can move into R. The other arm cannot increase. The column
case is symmetric and forced singleton corners have the same proof
as before. Both arms thus stay within OPT. At every pre-release peak
D+R+C ≤ OPT+OPT, as required.

The proof uses only realized partner-prefix charges. Arbitrary prior
correlations, including correlations between directions, are allowed.
An output which stays live may be assigned permanently to either
endpoint at revelation. Use that same realized assignment for comparison.
The total bill for any competing schedule is unchanged by the split.

## An exact offline comparator

Let T(i,j) be the sum of g over the union of the first i complete
rows and first j complete columns. Let X(i) be the sum of the first i
row refunds aᵤ(n)−Aᵤ. Define Y(j) analogously. The following
[dynamic program](../../../reach/ordered/paired/lifetime/optimize.rs)
finds OPT even among all interleavings preserving partner order.

At a boundary state (i,j), all and only those i rows or j columns
are done. Suppose the next release in an optimal continuation is row
i+1 at its last cell. Any extra interior events before that release
may be delayed, in their original relative order, until just after
it. Indeed all newly advanced cells in that row need only its earlier
cells and the already completed rows. The delayed events cannot be
prerequisites for them. They also release nothing. Both the reordered
prefix and the replay of delayed events are bounded by the original
pre-release bill, since that bill included all their nonnegative
increments, and the replay additionally receives the same refund.
The argument for a column is symmetric. Repeating this exchange
gives an optimal path of complete strips.

For 0 ≤ i < m and 0 ≤ j < n, consider just two transitions.

```text
i+1 < m     finish row i+1        cost T(i+1,j) − X(i) − Y(j)
j+1 < n     finish column j+1     cost T(i,j+1) − X(i) − Y(j)
```

The terminal state (m−1,n−1) pays T(m,n)−X(m−1)−Y(n−1).
Minimize the maximum of the immediate and continuation peaks.
A suffix-area recurrence computes T in O(mn) time. The resulting
optimum and its strip word require O(mn) time and space in the
implemented comparator. The input profile comes from a complete
earlier call and must be charged separately. An oracle optimum is
useful for judging the online rule on the same request.

Neither straight sweep always suffices. For n≥3 give both axes
aᵢ(j)=bᵢ(j)=K once j≥i and one on earlier positive partners.
Retentions vanish. Both straight sweeps cost nK+1. Alternating a row
and a column leaves at most two heavy clocks and at most 2n other
positive fees, so costs at most 2K+2n. Taking K=n² gives an
unbounded ratio. This is a capacity example, independent of any one
RDF image.

## Limits of the model

For a 3×3 profile, let the first two clocks on each axis cost one and
the last cost 100 throughout. A transient 200 bytes at the center,
released immediately, lets an unrestricted schedule do the first
2×2 block for peak 204 and pay no more thereafter. Any strip order
must open an expensive clock before the center. Its best peak is 303.
One can drop arbitrary transient fees, optimize the monotone part,
then add the largest transient fee as a safe upper bound. The
same additive charge is valid on top of either online guarantee. The
original online rule can need all of it. In its equality family take
δ=1 and add a temporary fee of L−1 to the last cell of the first
row. The column sweep still pays at most L. The original rule pays
3L instead of 2L+1.

The external rule can approach three when measured with unrelated
transients. Take n×n with n≥3. The first two rows and columns are
free and every later clock costs one from first use, with zero
retention. Add n−1 transient bytes at the second row's second cell.
The external rule balances activations on the first row and column,
then reaches the charged cell with both remaining sets of n−2 unit
clocks live. Its peak is 3n−5. An unrestricted order can finish the
first 2×2 rectangle immediately, then sweep remaining cells in row
order with at most n−2 columns and one row live. Its peak n−1 is
necessary for the transient alone. The additive allowance is
therefore sharp in the limit. This family is in the independent
pressure test and [the local cases](test_online.py).

A decrease inside a clock can make its old charge disappear before
the comparison partner, invalidating the crossing lower bound. Use
monotone capacity reservations or a cumulative envelope if release
timing is unknown. Dynamic cache misses, arbitrary transient costs,
an executor that drops and recomputes clocks and a sparse demand graph
need their own arguments.

## Relationship to prior work

With constant capacity from each endpoint's first use until its last,
the relevant object is weighted pathwidth plus one. In the complete
bipartite case the optimum is the lesser of the total row weights
plus the largest column and the total column weights plus the largest
row. This follows directly from the [Bodlaender–Möhring join
recurrence](https://doi.org/10.1137/0406014), restated as
[Theorem 22 here](https://www.mdpi.com/1999-4893/18/7/386),
and [Mihai–Todinca's weighted clique substitution, Observation
1](https://www.univ-orleans.fr/lifo/Members/todinca/PS/pwdhard.pdf#page=3).
In interval terms, if row lifetimes are pairwise intersecting, every
column overlaps their common intersection. Otherwise all columns
span the gap between two disjoint rows and meet simultaneously on
every row. A straight sweep realizes the corresponding bound.

In fact polynomial solvability of the full offline problem follows
from [Gottschau et al., Definition 26](https://arxiv.org/pdf/1905.13740#page=16)
and [Corollary 30](https://arxiv.org/pdf/1905.13740#page=18) on
convex bipartite precedence. Make one acquisition job of cost g
per cell. Refund aₖ(n)−Aₖ after all cells in rows through k, and
refund bₗ(m)−Bₗ after all cells in columns through l. In the order
of refunds R₁,…,Rₘ,Cₙ,…,C₁ each cell's successor set is an interval.
Omit zero refunds. The remaining successor sets stay intervals.

Every partner order is feasible with eager refunds. Conversely process
the budget schedule's refunds in order. At each one, execute remaining
cells in its prerequisite rectangle in grid order and release every
newly completed clock immediately. The rectangle is a down-set, hence
every added cell is legal. Acquisitions so far form a subset of
those paid in the comparison prefix, and every earlier refund has
already been realized. Even the last pre-refund charge cannot exceed
the comparison peak. If only zero refunds remain, append remaining
cells in grid order. That suffix is bounded by the final cost of
the comparison schedule. This proves equal optima. The direct strip
recurrence above avoids constructing the explicit incidence relation.
The contribution here concerns the specialization and the online case.

Related antecedents include [minimum open stacks](https://users.monash.edu/~mbanda/papers/informsjoc.pdf),
[budget minimization with precedence constraints](https://arxiv.org/abs/1905.13740)
and [peak-memory scheduling of computation graphs](https://arxiv.org/abs/2312.13526).
Here a cell's acquisition is a nonnegative job followed by its
mandatory refunds. Online precedents include [Blelloch, Gibbons
and Matias](https://www.cs.cmu.edu/~guyb/papers/jacm99.pdf#page=21),
who compare dynamically revealed parallel work to a sequential
baseline with processor and critical-path overhead, and [Babcock
et al.](https://vldb.org/vldb_journal/index.php/component/article_manager/article/905),
who schedule streaming operators for bursty input and study latency
constraints. Our comparator sees every realized profile and minimizes
peak across all legal partner orders. The narrower contribution under evaluation is
the ordered two-axis specialization, its charged online rule with
unknown increments, and transport of the concrete paired search
including retained witness storage. No claim is made to introducing
weighted pathwidth or the cumulative budget objective.
