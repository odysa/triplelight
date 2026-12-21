# What if posting prices vary across queries?

[Recomputed price tables](../bench/results/crj-corpus/v3/prices.md)

A single global price and a price chosen separately per query give
different worst cases. This matters when interpreting delivery and
posting counts from [the third WDBench subgroup](crj-corpus-v3.md).
Charging for a posting is a model of work. A distinct posting need
not miss the hardware cache or cause a physical read.

[Recomputed offline comparisons](../bench/results/crj-corpus/v3/offline.json) ·
[Observed alternatives and frozen transfer](crj-corpus-price-risk.md) ·
[Exact cuts](crj-posting-oracle.md#pricing-both-readings-and-per-root-work)

## Which comparator is valid?

We reuse the exact cut receipts for the two deterministic-prefix
models. Each feasible pair of prefixes decides a demanded key
by the corresponding witness or exhaustion rule. Meeting also
allows the two endpoint searches to reach a common vertex. For
query $q$, let $E$ count delivered events and $U$ count distinct
oriented postings. The offline objective is

$$
F_q(p)=\min_{\text{feasible prefixes}}(E+pU).
$$

For each of paired and meeting separately, the
[checker](../bench/vldb/crj/corpus_v3_offline.py) binds three
references with fixed digests.

* The [event cut](../bench/results/crj-prefixes/report.json) gives
  $F_q(0)$ and the ordinary traversal counts.
* The [posting cut](../bench/results/crj-posting-oracle/wdbench.jsonl)
  gives $U_q^*=\min U$ and predicts the memoized and union schedules.
* [Mixed cuts](../bench/results/crj-posting-oracle/mixed/wdbench.jsonl)
  give $F_q(1),F_q(4),F_q(16)$ and predict the corresponding weighted
  schedules. Each cut must have equal lower and upper bounds. The two
  cut files must agree on demand and traversal commitments.

The verifier requires the whole family of five schedules to match
before including an ID in a fitted comparison. Each must have a typed
HDT answer, the earlier ordered batch shapes, one eligible batch and
no fallback. It compares input rows, both endpoint counts, distinct
pair count, deliveries, edges, postings, edge postings, replays,
replayed edges and rounds against the independent predictions.
The three weighted arms must reproduce the dual and funded totals.
At their respective internal prices $\alpha$, the measured costs
must satisfy $E+\alpha U\le 2Y\le 2F_q(\alpha)$ for recorded dual
$Y$. The earlier [oracle checks](crj-posting-oracle.md#frozen-wdbench-comparison)
verify the commitments against private demand and traversal streams.
The new runs publish aggregate agreement. They cannot establish
event-by-event identity from these counters alone.

A sealed frontier can replace a suffix of deliveries with another
root's proof. Its private event bill need not be feasible in the
ordinary prefix model. For that arm we check only shape, answer and
the [posting lower bound](crj-posting-oracle.md#observed-edge-results).
The virtual suffix adds no distinct postings. Seal is absent from
the five-arm game. Both training winners are separately scored
against **recorded** alternatives in the transfer study.

```mermaid
flowchart LR
    subgraph Before
      E[Eligible shapes and counts] --> O[Best recorded arm at each price]
    end
    subgraph After
      E --> A[Check each ordinary schedule]
      P[Prefix and posting cuts] --> A
      W[Three mixed cuts] --> A
      E --> S[Sealed frontiers]
      P --> U[Posting bound only]
      S --> U
      A --> C[One global price]
      A --> V[Independent query prices]
      A --> Q[Arbitrary query frequencies]
      C --> F[Fit and omit each query]
      V --> F
      Q --> F
    end
```

## A certificate with two exact endpoint cuts

Fix a distribution over schedules before the query or price is
revealed. Write $C_q(p)=\bar E_q+p\bar U_q$ for its expected charge.
Our quantity is the expected bill divided by the offline bill. The
adversary can know the distribution but cannot condition the workload
on the realized draw. All denominators below are positive.

**Finite interval.** Suppose each price lies in $[l,h]$, here
$[1,16]$. For any fixed policy, the supremum of

$$
R=\frac{\sum_q C_q(p_q)}{\sum_q F_q(p_q)}
$$

occurs at an endpoint assignment. Indeed $F_q$ is concave as a
minimum of affine functions. For any $t\ge0$, $C_q-tF_q$ is convex
in price. Its maximum is attained at an endpoint. If any assignment
achieves $R\ge t$, the sum of these differences is nonnegative.
Moving each price to a maximizing endpoint preserves that sign.
For one common price the sum is itself convex after subtraction,
so only two assignments are needed. With arbitrary query frequencies
take the largest single-query endpoint ratio, since the ratio of
sums is a weighted average of individual ratios. The fixed multiset
with independent prices is between those two cases.

**Separation for independent prices.** An exact worst assignment
for $n$ queries needs just $n+1$ candidate sums after sorting. Put

$$
d_q=F_q(h)-F_q(l)>0,\qquad
s_q=\frac{C_q(h)-C_q(l)}{d_q}.
$$

At the optimum ratio $t$, changing query $q$ from low to high
increases the difference objective by $d_q(s_q-t)$. Select all
positive increments and no negative ones. A tie can go either way.
There is therefore a maximizing assignment that takes a prefix of
the $s_q$ sorted from largest to smallest. Start with every query
at $l$ and inspect every prefix sum. This takes $O(n\log n)$
comparisons and $O(n)$ additions after the endpoint costs are known.
It does not require the intermediate $p=4$ cuts. We retain that
price to check the weighted run and its observed ratio.

**Example.** Take two queries with respective offline $(E,U)$
pairs $(1,1)$ and $(4,1)$. A particular schedule uses $(4,1)$
and $(4,4)$. These are illustrative costs. At prices from 1 to
16 the worst common ratio is $88/37$. Charging the first query
1 and the second 16 gives $73/22$, the worst independent ratio.
Putting all frequency on the second query gives $68/20$.

**All nonnegative prices.** Put $e_q=F_q(0)$ and $u_q=U_q^*$.
A finite set of feasible prefix costs gives
$\lim_{p\to\infty}F_q(p)/p=u_q$. With a common price the worst
ratio is the larger of the two **pooled** endpoint ratios.
With independent prices on the same fixed multiset it is

$$
\sup_{p_q\ge0} R =
\max\left\{
  \frac{\sum_q \bar E_q}{\sum_q e_q},
  \max_q\frac{\bar U_q}{u_q}
\right\}.
$$

The lower bound $F_q(p_q)\ge e_q+p_qu_q$ turns the right-hand side
into an upper bound by a weighted average. All prices zero give
the first term. Sending one price to infinity with the others fixed
approaches the second. With arbitrary frequencies the pooled event
term becomes $\max_q\bar E_q/e_q$. Thus unrestricted price variation
can isolate a single query's posting bill even when the query mix
itself stays fixed.

### Fitting and testing a choice

Each endpoint assignment gives one row of cost ratios against exact
offline cuts, one column per schedule. We minimize the largest row
expectation with the [rational matrix game](crj-corpus-price-risk.md#choosing-a-distribution-and-checking-its-optimum).
The unrestricted case uses only the rows above and a redundant
pooled posting check. The finite independent-price solver starts
with the two common-price assignments. Add a worst violating mask
until none exists. A restricted game supplies a lower bound from
its dual. The final distribution passes the full separation check,
proving the upper bound. Each violation adds a previously unseen
mask, so termination takes at most $2^n$ distinct rows. The fast
separation step does not imply polynomial total running time for
this implementation. Pure scores use their own worst assignments,
which need not occur among the generated rows.

These steps use established [fractional programming](https://pubsonline.informs.org/doi/10.1287/mnsc.13.7.492)
and [cutting-plane](https://epubs.siam.org/doi/10.1137/0108053)
arguments. The sorted-prefix calculation can also be read as an
[interval-weighted average](https://doi.org/10.1016/j.cie.2019.07.035)
of a fixed base ratio and optional increments of magnitudes $d_q$.
Our question is how much price information these particular offline
cut receipts provide when replaying measured CRJ schedules.

[Regression tests](../bench/vldb/crj/test_corpus_price_range.py)
enumerate assignments on all ten frozen queries for each model and
policy. They also check 125 three-query examples and 48 four-query
games against explicit assignment matrices, including primal and dual
certificates for mixtures, and verify that the omitted query's cost
cannot affect its training fold.

For each model we remove one query at a time, solve on the remaining
queries and charge only the omitted case under that choice. In a
pure tie the first available policy wins in order of memo, union,
then weights 1, 4 and 16. A pure optimum is preferred for mixtures
if it satisfies the full constraints. All pure training ties are
retained. With arbitrary frequencies the smallest possible held-out
maximum under those tie choices is the maximum over omitted queries
of the best tied policy's individual ratio. The largest possible
maximum replaces best with worst. Each fold chooses independently.
These extrema describe sensitivity to tie handling. Choosing the
better policy after seeing an omitted result would leak test data.

## WDBench results

Each interface independently reproduced all 100 predicted ordinary
schedule/query combinations, five schedules over ten IDs for each
model. The [two comparison panels](../bench/results/crj-corpus/v3/offline.json)
have the same digest. Numbers below give one copy of each query per
model. They do not pool the interfaces as independent samples.

| Model | Events | Price 1 | Price 4 | Price 16 | Postings |
|---|---:|---:|---:|---:|---:|
| Paired optimum | 410,929 | 478,316 | 652,060 | 1,188,887 | 38,149 |
| Meeting optimum | 409,593 | 477,158 | 650,838 | 1,188,863 | 38,149 |

At the three fixed prices the weighted policies ran within twice their
own joint optimum, including every individual query. A successful bid
at one price need not transfer to another. On meeting, the weight-1
policy spent 1.588 times the price-1 optimum, then 2.610 times the
price-16 optimum when we repriced that same work. Weight 4 gave
the lowest meeting event ratio among these five policies, 1.390.
Union had the lowest posting ratio, 1.858. Choosing based on just one
endpoint can therefore change the answer.

### How much does price variation matter?

| Prices | Model | One common price | Independent prices | Arbitrary frequencies |
|---|---|---:|---:|---:|
| 1 to 16 | Paired | 1.464880 | 1.466313 | 2 |
| 1 to 16 | Meeting | 1.461197 | 1.463106 | 2 |
| All nonnegative | Paired | 1.861543 | 2 | 2 |
| All nonnegative | Meeting | 1.858240 | 2 | 2 |

Each entry minimizes the worst expected ratio to the corresponding
offline comparator. A pure union policy attained the mixed optimum
in all twelve cells. The bounded independent-price game needed just
one extra assignment beyond the two common endpoints for each model.
In meeting it set the high price on `/234`, `/124`, `/123` and
`/143`. In paired it also set the high price on `/126`. The
effect here is small. The [implementation](../bench/vldb/crj/corpus_price_range.py)
retains the exact dual witness and ID order for each assignment.
These retrospective fits give no uniform guarantee on new graphs.

### A tied training optimum hides an expensive omission

On `c2rpqs/234` all five policies deliver 358 events and purchase
358 postings against separate optima of 179 each. The two mixed
endpoint cuts on this query are 358 and 3,043. Every policy therefore
hits exactly two at each endpoint. Even randomization cannot improve
that value when this one query may dominate.

The bounded game with arbitrary frequencies ties union and weights
4 and 16 on all ten queries. Omitting `c2rpqs/143` makes **every**
policy a training minimizer. The registered order then chooses memo.
Its held-out maximum is 3.5613 in paired and 3.5589 in meeting.
Choosing union on that fold would keep both full held-out maxima at
two. The attainable extrema over tied choices are [2, 3.5613] and
[2, 3.5589].

The unbounded game instead chooses union on that omission and obtains
a held-out maximum of two. It still admits choices as high as 2.9599
and 2.9557 under other exact pure ties. The two folded scores use
different policies. Restricting the price range for a **fixed**
policy cannot increase its worst ratio. Fitting again and using a
tie rule changes the policy. This is an exploratory sensitivity check
with access to prior cut predictions. Only the separate
[synthetic transfer](crj-corpus-price-risk.md#synthetic-transfer-with-a-fixed-tie-rule)
uses the public pre-scoring decision.

## Replay

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
r=bench/results/crj-posting-oracle
python3 -B -m bench.vldb.crj.postings.report | cmp - "$r/report.json"
python3 -B -m bench.vldb.crj.postings.mixed | cmp - "$r/mixed/report.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus_price_range.py'
python3 -B "$c/corpus_v3_offline.py" "$b" --verify "$b/v3/offline.json"
python3 -B "$c/corpus_price_tables.py" "$b/v3" --verify "$b/v3/prices.md"
```

The reports use rational pairs of numerator and denominator. Each
mask follows the query order in its panel. A one denotes the high
price, zero the low price. Under unbounded prices the endpoints are
the posting and event cuts respectively. The two interfaces run
through the checker separately. If the resulting comparison objects
are byte-identical they share one digest-addressed record.
