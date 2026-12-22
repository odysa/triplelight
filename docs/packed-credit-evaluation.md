# Can earlier savings pay for direct acquisition?

**550 of 3,712 active source-cache schedules cannot fit their earlier
ceiling** when direct acquisition must pay for simultaneous vector
descriptors. This holds even at the smallest compatible demand,
allowing perfect offline placement of extra calls. Each misses by at
most 32 B at full demand. For four positive schedules a single opening
needs 16,394 B against 16,384 B available.

There is also a favorable subset. Of the 51 [previously positive
policies](packed-history-evaluation.md) common to both request orders,
**exactly 37 can eliminate all vector submissions in both orders**
while retaining a strict total call saving and meeting every cumulative
limit. The remaining 14 fail in at least one order even at the most
favorable demand. Across all 102 runs, keeping one call in reserve
and spending other reductions as they arrive attained both offline
work minima at both endpoints.

These are mathematical and directory-replay results for fixed prior
choices. They do not establish latency, throughput or a production
memory reduction. The [registered follow-up](packed-credit-protocol.md)
keeps all 4,608 schedules of 170 forced scans from distinct WDBench
queries on the 1,253,567,798-triple index. The 896 schedules with no
opening remain in the archive. Policies and orders reuse requests.

```mermaid
flowchart LR
    subgraph Earlier
        F[History admission] --> A[Align at each original call price]
    end
    subgraph Analysis
        D[Same decisions and virtual balance] --> P[Fixed per-request credits]
        C[Two-cut counts] --> M[Zero to two extra submissions]
        M --> W[Least feasible workspace]
        P --> W
        W --> R[Mandatory spending and three residual ranks]
        R --> T[Latest feasible placement]
        P --> G[Separate greedy and no-spend controls]
    end
```

## Fixed actions and physical budgets

Each opening reads contiguous complete frames directly into temporary
and retained regions. Freeze the prior admission, granted byte cap,
retained interval, replacement, payload rewards and all non-opening
prices. Apply the [two-cut model](packed-alignment-evaluation.md) with
complete successful positional reads and a fixed 16 B per caller-side
vector descriptor. Two successive two-slice reads reuse one 32 B
array. A three-slice read requires 48 B. Scalar submissions need no
vector array.

At each request `i` let `b_i` be the cumulative reference reads minus
cumulative reads priced at each opening's fewest possible calls.
Deduct one at the final request when the original policy strictly
saved calls. All balances are nonnegative. They may fall if the
underlying policy has permission to spend prior savings.
The physical router may spend `d_i` extra submissions only when
`Σ_{j≤i} d_j ≤ b_i` at **every** request, including non-openings.

For either geometry `U` (full) or `E` (compulsory), keep the conservative
grant. Credit `E` with any difference between the two minimum prices.
All 54,870 pairs happened to have identical minimum call counts.
The endpoint guarantee does not depend on that equality. Trim any
valid `U` grouping to an intermediate demand and again to `E`.
No submission grows, and each still uses a subset of its previous
regions. This brackets the optimum at fixed reference limits for
total descriptors, vector calls and required workspace.

## Three ranks give a common minimum

The two-cut theorem gives the only possible efficient cost curves.
Read each row left to right, starting at the minimum call count.
One extra call advances one column. Each available step is a token.

| Class | Descriptor totals | Vector totals | Openings at U | At E |
|---|---|---|---:|---:|
| None | 0 | 0 | 29,590 | 32,055 |
| High | 4 → 0 | 2 → 0 | 0 | 0 |
| Ordinary | 2 → 0 | 1 → 0 | 25,254 | 22,815 |
| Ordinary | 4 → 2 → 0 | 2 → 1 → 0 | 0 | 0 |
| Pair | 3 → 2 → 0 | 1 → 1 → 0 | 26 | 0 |

Count the maximum feasible tokens in three nested sets. Write `z`
for high only, `r` for high plus ordinary and `x` for all. For any
one set, begin with zero and update once at each request.

```text
rank ← min(b_i, rank + available tokens at i)
```

This is exact. Every feasible choice obeys the two bounds. Conversely,
adding all local tokens to a maximum prefix then discarding any excess
meets the new bound and cannot violate an earlier one. At a paired
opening a single token always means the first step.

The maximum savings in descriptors and vector submissions are,
respectively,

```text
2r + 2z + floor(3(x−r)/2)
 r +  z + floor( (x−r)/2).
```

**Upper bound.** Suppose a schedule takes `h` high tokens, `a`
non-pair tokens including the high ones, and `m` tokens in total.
They obey `h≤z`, `a≤r` and `m≤x`. Each of the `m−a` paired tokens saves
one descriptor, with an extra descriptor and a vector saving only on
the second step. At most `floor((m−a)/2)` pairs can be completed.
The two expressions above with `a,h,m` replacing `r,z,x` are therefore
bounds. Each is nondecreasing in all three variables.

**Attainment.** Treat each permitted extra submission as an element
with the given prefix capacities. These constraints are a special
case of a [laminar matroid](https://arxiv.org/abs/1606.08354).
For completeness, take two feasible sets with the second larger.
A token outside the last tight prefix of the first can be added to
it. The second set has no more elements than the first inside that
prefix, so contains at least one new token outside. With no tight
prefix every new token is available. This proves augmentation.
Extend a maximum high set first to `r` and then to `x`. Neither
extension can increase the earlier saturated ranks. The nested
choices follow the classical [matroid greedy principle](https://doi.org/10.1007/BF01584082).

The pair reward requires another step because the second token has
the greater marginal value. Within each class move the chosen tokens
to the **latest** corresponding positions. No prefix count increases.
All paired tokens then form completed pairs except possibly a single
first step. This attains both formulas in one schedule. Three counts
suffice for the values, and a reverse pass recovers the placement.
The result uses the two-cut cost alphabet and a single chain of
prefix limits. It makes no claim of a new general matroid algorithm.

## Exact local peak and a failure certificate

Let `a_i` be the pre-existing charge. It includes the live lease
with its 176 B header or the idle 16 B state, plus `8(h+1)` B for a
ring of length `h`. Write `P` for the maximum. Trial ceiling `B≥P`
leaves `B−a_i` bytes available while opening. Minimize calls at each
position subject only to that space.

* At least 48 B permits the minimum-price route.
* With 32 through 47 B, only a forced three-slice call requires one
  extra submission.
* Below 32 B all cuts must align, so take every available step.

These substitutions are necessary by the two-cut theorem. Together
they are sufficient exactly when no cumulative limit is violated.
Binary search between `P` and `P+48` finds the minimum `B*`.
Either `B*=P` or the earliest offending prefix at `B*−1` proves
minimality. Using `a_i=0` throughout gives the minimum uniform scratch
allowance separately.

There is an equivalent one-pass bound. Give each possible extra step
a threshold equal to the local charge plus the simultaneous bytes
**before** that step. A three-slice opening contributes thresholds
`a_i+48` and `a_i+32`. A step is mandatory exactly when its threshold
exceeds `B`. At each prefix take the `(b_i+1)`th largest threshold so
far, using zero when too few exist. The maximum of these values and
`P` is `B*`. A streaming evaluation keeps counts above the current
lower bound and discards the smallest live level whenever too many
remain. All future ceilings are at least this bound. Since every
charge is integral and each seen opening raises the bound at least
to its charge, there are at most **48 distinct live levels**.
This computes a value, without predicting future placements.

At any feasible ceiling, subtract the mandatory calls from every
affected cumulative limit and remove the paid prefix of each menu.
The residual curves belong to the same table. Thus the three-rank
solution also gives both work minima at `B*` or any larger ceiling.

The order of optimization matters in general. With one spare call,
consider consecutive openings charged 64 B and 96 B. The first can
eliminate four descriptors with one call, the second two. Spending
early minimizes descriptor work but reaches 128 B. Spending late
keeps the peak at 96 B and leaves four descriptors. In this replay
the work minima survived minimum-peak routing in **every** run.
A simple latest placement without the mandatory adjustment still
exceeded the policy ceiling on 556 full-demand runs, six avoidable.

## Where the ceiling binds

| Population | Active schedules | Scalar at U | Need 32 B at U | Need 48 B at U | Cannot fit original ceiling even at E |
|---|---:|---:|---:|---:|---:|
| No delay | 1,536 | 656 | 861 | 19 | 234 |
| One prior sighting | 1,312 | 420 | 889 | 3 | 224 |
| Two prior sightings | 864 | 310 | 554 | 0 | 92 |
| Total | 3,712 | 1,386 | 2,304 | 22 | 550 |
| Earlier positive runs with delay | 252 | 186 | 66 | 0 | 4 |
| Positive in both orders | 102 | 82 | 20 | 0 | 0 |

Here the 32 and 48 B columns are minimum **uniform** scratch. The
combined peak can use slack in the current request. Of 3,712 active
schedules, 2,051 can keep the observed peak for every clip, 1,435
cannot do so at either endpoint and 226 depend on the clip. Against
the original policy ceiling instead, 3,162 fit and 550 are excluded
with no ambiguity. The largest increase over observed peak was 40 B,
while the largest excess over the policy ceiling was 32 B.

For example, in corpus order with `h=64` and gate one, policies 84–87
have a common ninth request after eight idle ones. Both endpoints
give `(l,k,r,s,t,m)=(0,1,1,1,1,1)`. There is no accrued credit.
Keeping one read needs two descriptors in addition to 15,666 B of
payload, a 176 B header and 520 B of history. The total is 16,394 B.
The other route requires a second call immediately. The eventual
four-call saving cannot finance it retroactively. These four choices
repeat a single physical obstruction.

The minimum combined peak counts simultaneous caller-side descriptors
for one opening and the specified live state only. The fixed source
and decoder workspaces, planner or offline tables, any separate
controller counters, allocator slack, kernel memory, concurrent
queries and the rest of the query ledger are outside this charge.
The [native probe](packed-acquire-evaluation.md) still uses fixed
stack views. No lower RSS or reduced allocator request is inferred.

## Can a causal route realize the savings?

For a policy that never spends earlier credits itself (`free`),
the cumulative balance before the final deduction is nondecreasing.
The immediate repeat test requires `l+r≤m` at `U`. A forced
three-slice call would need `m+2−l−r=1`, contradicting that test.
At `E` the retained interval touches an edge. Both endpoints thus
need at most two simultaneous descriptors on these policies.

Reserve zero or one call **in advance**. At each opening spend as
many available extras as possible while leaving that reserve whenever
earned. The cumulative spending is the rank recurrence with the
balance reduced by the reserve and floored at zero. Under these
stronger prefix limits the route takes as many tokens as possible.
For ordinary steps alone this is optimal. With high steps possible,
it earns at least half the optimal descriptor and vector savings.
This is tight in the abstract model. A single usable credit first
encounters a two-descriptor opening, then an opening with widths
`2 | 1,1 | 2` at cap three. The latter saves four descriptors for
the same one extra call. Waiting would double the gain.

Compared to an oracle reserving only at the final request, the
stronger reserve loses at most one token, since reducing each prefix
limit by at most one reduces the final rank by at most one. On
ordinary steps this is one vector. It can be unavoidable. A lone
useful opening with balance one may be followed by a second credit or
by no further saving. Any route preserving strictness on both endings
must decline the opening. The offline route can take it on the first
ending. A positive multiplicative guarantee against this terminal-only
oracle is impossible on such streams.

For a policy with its own withdrawals (`bank`), a second router can
double spend. A balance sequence `2,0,1` and one ordinary opportunity
at the first position defeats even a one-call reserve. The original
alignment with no extra spending is always safe for cumulative calls.

| Full-demand populations | Original descriptors | Offline descriptors | Extra submissions | Unsafe with constant one-call reserve |
|---|---:|---:|---:|---:|
| Free | 25,610 | 24,164 | 723 | 0 |
| Bank | 24,976 | 24,412 | 284 | 47 |
| All | 50,586 | 48,576 | 1,007 | 47 |
| Delayed only | 12,943 | 11,773 | 587 | 31 |
| Prior positives in both orders | 235 | 94 | 72 | 0 |

For the free controls, 28 of 2,304 one-call-reserve runs missed the
descriptor optimum by exactly two each. The bank controls incurred
2,933 violating prefixes under that same rule. Of all prior common
positives, the full endpoint needed 116 vector calls before and 47
after. The reduction was concentrated in reverse order, which spent
70 of the 72 extra submissions. These observations retain selection
bias and provide no guarantee for a new workload.

The archive also reports an unconditional zero-reserve control
and a retrospective split by prior strictness. Choosing a reserve
based on the eventual outcome is diagnostic only. The two causal
controls each use their own declared target for the entire stream.

## Reproduction

The [4,608 paired records](../bench/results/vldb-packed-acquire/credit.json.gz)
contain the ordered key `[order,h,gate,policy index]`, the prior ledger
`[saved,copied,final credit,peak]` and the two endpoint reports `U,E`.
Each path lists one extra-spending digit per opening, in order.
Work is `[descriptors,vector calls,combined peak,uniform scratch]`.
Violations retain every zero-based offending prefix and shortfall.
The two greedy paths use zero then one reserved call. Empty paths
and zero-reward schedules are retained.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-acquire/credit.json.gz
python3 -B "$p/credit_study.py" new-credit.json.gz
python3 -B "$p/credit_replay.py" "$a" > credit.json
python3 -B "$p/credit_replay.py" new-credit.json.gz > new-credit.json
cmp credit.json new-credit.json
shasum -a 256 "$a" credit.json
python3 -B -m unittest discover -s "$p" -p 'test_credit*.py'
```

Replay authenticates both earlier archives and regenerates every
strategy. A spend-indexed dynamic program independently minimizes
each work and space objective over the actual request sequence.
Tests enumerate all legal partitions for one to five frames of
width one or two and all 14,000 three-opening menu and credit
instances with each prefix balance from zero to three and either
feasible terminal reserve. One pre-transfer test incorrectly expected
the second prefix to fail at 31 B for two successive three-slice
openings with credits `1,2`. The first already requires two extra
calls. The fixture was corrected before the solver freeze.

* Source `a9138c7f56ea3946f2d38d65db5901805e98ac97`
* Archive `8229bcae2dab9c2f1ceb79a861568f1e8dd803eed440d617feed81b05ac0b21d`
* Report `0e3f0003af48e288db41ebeaf49888a7c1b7080c126a3197f3eabc171f891ec7`

Both passes completed within the registered serial limits using
Python 3.14.5 on shared arm64 Darwin. Only public evidence was read.
No experimental default or production binary changed.
