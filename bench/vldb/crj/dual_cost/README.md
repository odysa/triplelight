# Balancing deliveries and distinct posting cells

Two roots can request the same posting cell. The distinct price counts
it once and the delivery price twice. This verifier checks a deterministic
scheduling rule. Its exact optimum concerns the **worst prefix of two upper
bounds on a fixed stream**. A different schedule on the same graph may
generate a different stream.

The [integer bounds and counterexamples](ROUNDING.md) separate this
fixed-stream result from actual graph prices. With meetings, an extra
limit on opposite purchases attains the common factor 1+√n for n
distinct nontrivial demands, including nonsquare n. Ordinary Product
can overshoot the distinct bound by almost half an event.

Run the standard-library checks from the repository root with Python 3.11+.

```sh
python3 -B -m unittest -v bench.vldb.crj.dual_cost.test_dual_cost \
  bench.vldb.crj.dual_cost.test_rounding
```

```python
from bench.vldb.crj.dual_cost import check_chain, verify_stream

cells = [(1, None), (1, 7), (7, None), (2, None), (2, 7), (7, None)]
report = verify_stream(cells, [True] * 5 + [False])
# Six deliveries, five distinct cells, five opposite events.
witness = check_chain(4, 5, 16, 2)
# 86 reverse cuts, four distinct variants, at most 132 remaining events.
```

The verifier requires one Boolean purchase bit per selected event. Keys
are tuples of two unsigned 64-bit IDs with `None` in place of the first
predecessor. Empty input has no ratio. The verifier uses an exact set of
keys and integer or rational arithmetic. It checks the stream supplied,
including its lengths and every decision. It cannot establish that the
caller supplied a complete, genuine graph trace.

## Prices and evidence

Orient one immutable directed graph so all demands have a common goal g.
Each distinct origin gets one selected FIFO breadth-first search. Keep
one opposite FIFO search from g on the transpose. Each search visits a
posting at most once. Deliver its neighbors in ascending ID order and
charge one event per returned edge, including revisits, plus one per
delivered list end, including empty lists. A cell is a posting head
and its previous neighbor, with separate namespaces for each direction.
A terminal cell after the largest possible ID still counts.

Resolve duplicate pairs from the saved verdict. Remove any free answers
such as active-domain identity and missing-predicate cases first. For a
positive-length self-query the seed alone cannot win. Count an actual
return before suppressing rediscovery. A direct arrival at the other
endpoint proves a path. When enabled, a common vertex in the two sets
of actual arrivals also proves one. Exhaustion settles the pair. Check
earlier opposite arrivals before treating opposite exhaustion as negative.

Process selected roots serially. An exhausted selected negative with
distinct endpoints publishes all reached vertices and its origin. Skip
whole postings in this retained union for free at their boundaries.
Neither positive prefixes, unfinished searches nor a failed self-return
can publish. Do not evict publications, restart a selected search or
change the FIFO order. Opposite exhaustion ends all further purchases.

Let F count selected deliveries, U distinct selected cells and R opposite
events. Opposite cells are all distinct. The distinct price is U+R and
the delivery price is F+R. Allocation, hash probes, free skips, memory,
decoded bytes and elapsed time are outside both prices.

## The two upper bounds

Use the same evidence rules for each comparison. An offline solution
buys an opposite prefix of r events and sufficient selected prefixes.
Let D minimize distinct price over **all root orders** and C minimize
delivery price in the **given order**. The offline solution can take
the opposite prefix first. No verdict is inferred from unobserved
edges or by reading arbitrary postings.

Split the online run just after the pair containing the r-th opposite
event. At r=0 split before the run. An earlier stop leaves no suffix.
For r below opposite exhaustion every eligible negative still requires
selected exhaustion. Let N be the union of their reachable sets including
their origins. N is closed and excludes g. The publishers collectively
buy all selected cells headed in N in every order. Deleting a closed
set of postings preserves the relative order of all outside events
because a deleted posting cannot discover an outside vertex. This
proves the publication claim inductively, even
when a publisher finishes entirely by skips.

Outside N, each remaining selected word after the split is contained in
its ordinary prefix through the first sufficient witness against r,
after erasing N. No vertex of N can lead to g. A meeting that became
available at the split must already have been checked, including a new
opposite arrival at an older selected discovery. Hence every selected
cell in the suffix belongs to the distinct union required by any order
at r. For the given order the earlier publications agree, so even the
number of suffix deliveries is at most the required selected prefix
lengths summed in that order. At opposite exhaustion the suffix is empty.

If U≤R on every prefix and each selected step buys at most one opposite
event, these splits give U≤D and R≤C. The prefix contributes at most r
distinct selected cells and at most r opposite events. Apply the two
suffix bounds and minimize over r. For nonempty runs this yields

    (U+R) / D ≤ 1 + R/U           (F+R) / C ≤ 1 + F/R.

The fixed order in C matters. Early positives may repeatedly traverse
a dead branch that a later negative could have certified first.

## Product rule

After free skips, include the *attempted* selected key in F and U.
Keep R at its pre-step value. Buy exactly one opposite delivery iff

    R (R+1) < F U.

The key is known before the next neighbor is read. Complete both
deliveries of a funded pair even on immediate success. Check for a
verdict after every step, including unpaired ones. Integer equality
leaves R unchanged. Widen before adding one and multiplying in a
fixed-width implementation. A per-head maximum predecessor suffices
to recognize new cells when every posting visit starts at its first
cell and advances in order, without jumps or eviction.

Fix the selected keys. For each nonempty prefix t let

    q_t(i) = max(i/U_t, F_t/i)       for positive integers i
    b_t    = smallest minimizer of q_t
    Q_t    = max over j≤t of q_j(b_j).

The increasing and decreasing terms cross at sqrt(F_t U_t).
Comparison at adjacent integers gives b_t as the first i satisfying
i(i+1)≥F_t U_t. Thus b_t is nondecreasing and U_t≤b_t≤F_t. With R_0=0
the rule gives R_t=min(R_(t−1)+1,b_t). Consequently U_t≤R_t≤b_t since
U rises by at most one. Inductively R_t≥F_t/Q_t as well. The candidate
b_t suffices by definition. The other candidate is at least
(F_t−1)/Q_t+1≥F_t/Q_t. At the first step all counts are one. Together
with R_t/U_t≤b_t/U_t≤q_t(b_t), this proves

    max over j≤t of q_j(R_j) = Q_t.

Even with foreknowledge, every sequence of integer counts faces this
lower bound on the same stream. If m distinct nontrivial roots remain
after free checks, F_t≤m U_t. Trying i=ceil(sqrt(m)) U_t shows both
graph prices have factor at most 1+ceil(sqrt(m)) against their respective
comparators. The verifier compares the peak with exact rational minima.
The tests separately optimize all legal count transitions by dynamic
programming for all 256 nine-step patterns of new and repeated keys.

**Lag is possible.** Give roots 1 through 5 one arc each to 500. Its
successors are 600 through 608 and goal 900. Give 900 extra predecessors
10 through 49. At step 49 the counts are F=49, U=19, R=30. The single
step optimum is 31 because 30×31=930<931. The earlier peak still covers
this loss. The full stream has 60 selected deliveries, 20 distinct
selected cells, 35 opposite events and peak 7/4.

## A deterministic lower bound with visible degrees

Consider deterministic policies limited to these FIFO prefix proofs.
Disclose all vertex IDs, sort order, demands and each labeled list's
degree, minimum and maximum, in both directions. The only additional
observations are paid cursor deliveries. Even a value deduced from the
summaries costs one event in a required prefix. The policy must prove
each answer even if promised all are positive. Suppose it guarantees factors
1+α for distinct cells and 1+β for deliveries. Then **αβ≥m**. The
following construction works with direct proofs and with meetings.

Each of m roots points to a single shared vertex a. Its list contains
d sinks followed by u_k. Add the chain u_k→…→u_1→g. Each selected
direct prefix pays two private events and B=2d+2k+1 common events.
For each j add c_j→u_j and h_j→v_j.
A common set of k sources points to every c_j. Two additional sources
bracket all incoming lists at u_j and v_j. Two additional sinks bracket
all outgoing lists at c_j and h_j. Place c_j and h_j before the chain
predecessor of u_j in ID order. All other labels are distinct and there
are no other edges.

The opposite cursor discovers each c_j before proceeding up the chain.
Each costs k incoming arcs, including already discovered neighbors.
Reaching u_k requires at least k(k−2) events. Before then no root or a
is reached. Even a meeting at u_(k−1) must pay all d sink ends before
selecting the edge out of u_k. Thus selected work is at least b+2 per
root with b=2d+3, or b+2m distinct cells.

Fix λ>0 and choose k proportional to sqrt(d) large enough that
k(k−2)>(1+λ)(B+2m). Run the policy on this graph.

* If R≥λB, either R alone exceeds (1+λ)(B+2m) or the selected union
  costs at least b+2m. Comparing with the all-selected price B+2m
  gives a limiting lower bound of 1+λ as d grows with m fixed.
* Otherwise let r=R. For every c_j→u_j still unseen in reverse, swap
  the two destinations to give h_j→u_j and c_j→v_j. The guards keep
  all extrema fixed and the swap preserves labeled degrees. Selected
  words and the first r reverse events agree, so the policy follows
  exactly the same transcript. At most one exposed c_j still has work
  pending. The modified opposite search can reach all roots in at most
  r+8k+5+m events. Allow two events at g, 5k at chain vertices, k+1 at
  one remaining c_j, k ends each for dummy and shared sources, two
  guard-source ends and m root arrivals at a. The event ratio is at least
  (m(b+2)+r)/(r+8k+5+m), with lower limit at least 1+m/λ.

For λ>α the first case eventually contradicts the supposed guarantee.
Let λ decrease to α to obtain the product bound. In particular the
common factor is at least 1+sqrt(m). The upper and lower factors coincide
for square m. No claim extends this lower bound to arbitrary probes,
extra metadata or alternative proofs. The finite checker verifies both
directions' summaries, all selected words, every integer cut r<λB and
the residual bound. It accepts a positive integer or exact Fraction for
λ and rejects insufficient k. Finite checks alone cannot prove a limit.

## Closest threshold analogy

[Tiedemann, *Online Resource Management*, §3.4, equation (3.29)
and Theorem 3.4.2](https://d-nb.info/1070686115/34#page=89) derives a
deterministic two-objective ski rental tradeoff. With fixed buy prices
B ≥ C, the excess for r rentals is the larger of r/C and (B−1)/(r+1).
The continuous crossing therefore has r(r+1) = C(B−1). Taking B = mC
and letting C grow gives the same limiting balanced factor 1+√m.
This antecedent matters for both the product expression and the
asymptotic tradeoff.

For one prefix of the posting model, substituting C = U and B = F+1
gives the same crossing equation as the adjacent-integer test for our
proxy. The integer objectives differ. For example, at U = 5 and F = 7,
the rental excess max(r/5, 7/(r+1)) is minimized at r = 5. The posting
proxy max(i/5, 7/i) is minimized at i = 6. The threshold analogy alone cannot establish a bound for
the traversals. The graph argument also needs a realizable delivery
sequence, a bound on repeated selected cells, early stopping and shared
negative evidence. The two offline comparators obey different ordering
rules. The graph construction restricts what the scheduler can know
before paying, even when it sees labeled degrees and extrema.

## Context

The [Census Bureau's account of Huntington–Hill rounding](https://www.census.gov/about/history/historical-censuses-and-surveys/census-programs-surveys/decennial-census/methods.html)
documents the geometric-mean boundary between adjacent integers.
[Haeupler and colleagues](https://arxiv.org/abs/2410.14638) and
[Požar](https://arxiv.org/abs/2608.26952) analyze bidirectional
shortest-path search under adjacency access models. Here the proof
rules concern multiple reachability demands and two separate prices.
The repository's [hidden gates](../hidden_gates/README.md) also
separate delivery and cell prices under a different information model.
These comparisons do not establish priority or general graph-search
optimality.
