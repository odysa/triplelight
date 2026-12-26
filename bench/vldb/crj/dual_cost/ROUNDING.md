# Exact integer bounds for meeting search

Use the [FIFO model and split bounds](README.md#the-two-upper-bounds).
F counts selected deliveries, U their distinct cells and R the opposite
events. D minimizes distinct price over all orders. C minimizes delivery
price in the given order. Both comparators have the same meeting permission
as the schedule. The prices are logical and the bounds assume completion.

Let n count distinct nontrivial roots and p count only roots that actually
pay at least one selected delivery. A free verdict or a search settled by
skips alone adds nothing to p. Ignore the empty run. The following table
assumes **meetings enabled** and writes s=√m.

| Rule | m | Bound on U+R | Bound on F+R |
| --- | --- | --- | --- |
| Ordinary Product | p | D + floor((1+√(4mD²−3))/2) | (1+s)C |
| Fixed cap | n | (1+s)D | (1+s)C |
| Paid-root cap | p | (1+s)D | (1+s)C |

Both caps retain the ordinary test R(R+1)<FU and require a second condition

    (R+1)² ≤ t U².

Use t=n for a fixed cap. For the paid-root cap, t is the number of roots
that have paid through the proposed step, including this root if it is
about to pay its first event. F and U also include this step. R counts
previous purchases. Test exact products without overflow. The extra factor
t can require more than twice the counter width. The cap is a scheduling
constraint. It limits neither total storage nor lifetime of certificates.

Since p≤n, the capped bounds and the [deterministic lower bound](README.md#a-deterministic-lower-bound-with-visible-degrees)
give the same worst-case common factor **1+√n**, including nonsquare n,
under the stated graph disclosures. The lower bound concerns declared
batch size. It does not assert tightness for every realized p.

## Distinct price and the half-event gap

For positive integer z the first integer b with b(b+1)≥z is

    b(z) = floor((1+√(4z−3))/2).

Indeed b(b−1)≤z−1. This formula rounds √z to the nearest integer.
Ordinary Product has R≤b(FU) even when its one-event pace leaves it behind
the target. Since F≤mU and U≤D, the first distinct bound follows. It is
strictly below (1+s)D+1/2. For a cap, R≤floor(√t U) because t and U
never decrease. Both rules keep U≤R. The two prospective targets b(FU)
and floor(√t U) are at least U, and U can increase by at most one.
Consequently the split bounds U≤D and R≤C still hold.

**A graph attaining the integer envelope.** For m≥2 put the roots on
a directed cycle in ascending order, wrapping back to root 1. Add an
exit path of length L≥m from root 1 to g. Order the cycle successor
before the exit. Optionally add a loop on root 1. Each search completes
every cycle posting before paying the final goal edge. Thus all m words
have the same set of u=2m+2L−2 cells, plus one if the loop is present.
Give g at least mu extra predecessors before the path predecessor, all
isolated from selected walks. The opposite is useless for these mu
events, so D=u and F=mu. The first root pays u fresh cells. Later U
is constant and b(Fu) rises by at most one per delivery because F≥u.
Ordinary Product ends with R=b(mu²).

For m=2, L=2 and the loop, D=7, F=14 and R=10. Distinct price 17
exceeds (1+√2)7. Both caps end with R=9 on this same selected stream.
The ordinary peak of max(R/U,F/R) here is 10/7. The capped last step
alone has 14/9. The exact fixed-stream proxy result therefore belongs
to **ordinary Product**.

Varying L and the loop realizes every integer u≥4m−2. For nonsquare m,
the fractional parts of su are dense in every tail. To see this, two
among 0,s,…,Ns agree modulo one to within 1/N by pigeonholing. Repeating
their index difference gives a circular mesh of spacing at most 1/N,
also after translating the starting index. Taking fractional parts just
above 1/2 makes b(mu²)−su approach 1/2. Thus the uniform additive
constant 1/2 cannot be reduced for ordinary Product.

## Why the exact delivery bound needs meetings

Use lower-case f,u,r at a prefix, counting completed steps. A proper
prefix has another selected delivery still to come. When m=1 each
delivery is fresh and paired. For m>1 a proper prefix with f>0 satisfies

    f < m u.

Otherwise each of the m roots has paid exactly the same set of u keys,
since no root can pay a key twice. They all have started, so the last
root must still be active. Every earlier positive selected witness,
including a meeting, also appears in the last root's arrivals. An earlier
opposite direct hit on a root x would meet the last root as well. Its
selected search has posted x and so must have arrived at x. An earlier
eligible negative would have published the last origin and prevented
that search from paying. An earlier failed self-return would have posted
g, impossible for another root that stops on arriving at g. These cases
exhaust the permitted evidence.

Induct on proper prefixes to obtain **f+1≤s(r+1)**, starting at zero.
A paired step adds one to both counts. For an unpaired step, either
the product or the cap refused.

* A product refusal gives f(f+1)≤mfu≤mr(r+1), using f<mu. If
  f+1>s(r+1) then f>sr+s−1≥sr, a contradiction.
* A cap refusal with t=m gives f+1≤mu<s(r+1).
* For t<m, integer refusal gives (r+1)²≥tu²+1. Thus
  m(r+1)²≥(t+1)(tu²+1)=(tu+1)²+t(u−1)²≥(f+1)².
  This covers a prefix where every root seen so far has paid all u keys.

If the last step is paired, the proper prefix before it gives F≤sR.
If the last step is unpaired, F<s(R+1) follows directly from refusal,
using only F≤mU for Product or F≤tU for the cap. In this case C≥R+1.
Indeed if C=R, split at an optimal opposite rank i≤R. The suffix contains
R−i opposite events and at most C−i selected deliveries. Every remaining
delivery must be paired. At i=R the suffix is empty and the last step
was itself the pair reaching R. This contradicts a last unpaired step.
In both cases F+R≤(1+s)C.

## Direct-only failures

The distinct bounds still hold without meetings. The delivery argument
can fail precisely where earlier opposite arrivals no longer settle
the last root. These all-positive examples have R=C and F>√m C.

| Rule | Opposite first-arrival ranks by root | F | C |
| --- | --- | ---: | ---: |
| Ordinary | 13, 19 | 27 | 19 |
| Ordinary | 43, 61, 75 | 130 | 75 |
| Fixed or paid-root cap | 7, 10 | 15 | 10 |
| Fixed cap | 9, 13, 16 | 28 | 16 |

For the first row, roots 1 and 2 share goal 100. Give 1 the neighbors
2,3,4,5,6,60 and give 2 the neighbor 1. Add 60→100, five decoy edges
from 10 through 14 into 100 and four from 20 through 23 into 60.
The opposite reaches 1 on event 13. Root 2 repeats the same 13 selected
cells before 60→100. With meetings it stops as soon as it enters 1.
The tests generate equivalent labels and all four rank patterns, and
enumerate every opposite prefix for the two offline prices.

For ordinary Product alone a weaker direct-only inequality explains why
the exceptions are small. At every prefix f≤s√(r(r+1)). Refusal proves
this by squaring. A paired step preserves it since √(r(r+1)) increases
by at least one per increment of r. If C>R this suffices for the exact
factor. Otherwise the final step must be paired by the split above, so

    F ≤ 1+s√((R−1)R) < sR+1−s/2.

Thus ordinary Product has the exact direct-only delivery factor for
m≥4, while m=1 is immediate. The finite counterexamples establish the
failure at m=2,3. The graph fixtures in test_rounding.py have positive
demands only. The proof for mixed verdicts uses the full retained
negative union and one serial selected search per distinct root.

## Why nested neighborhoods alone are insufficient

Even the two-root example below fails if one keeps the ordering of
a nested bipartite cover but forgets the graph. Let a selected row have
edges to opposite slots 1 through τ. Price a distinct slot at one. For
the delivery price, charge one per selected row even when two rows
share a label. Group the rows into two serial streams.

| Stream | Selected labels | τ in row order |
| --- | --- | --- |
| First | G, H | 2, 2 |
| Second | H, G, I | 3, 3, 3 |

A row requires a selected payment while the opposite count is below
its threshold. The capped rule sees every row. It buys opposite slots
on rows 1, 2 and 5. On row 4 the third purchase would exceed the cap
since 9 > 2·2². At that proper prefix F = 4 = 2U. The final delivery
price is 5+3 = 8. Buying the three opposite slots covers all rows. A
matching using rows 1, 2 and 3 and slots 1, 2 and 3 proves optimality,
so 8/3 > 1+√2.

No label appears more than twice, and the thresholds never increase
inside either stream. The proper-prefix argument above rules this
execution out in the meeting model. The example separates that premise
from a mere bound on the number of uses of each cell. The
[finite test](test_relaxation.py) computes the cover by enumerating
subsets, independently of the schedule.

### Hidden continuation

The obstacle also holds for an arbitrary deterministic policy in a
restricted version of the abstract problem. The scheduler learns a row
and its threshold only when the row is due. It irrevocably chooses
zero or one opposite purchase with each required selected payment.
There is no prepass, lookahead or disclosure of the remaining length.
Both inputs start with the two streams G,H and H,G and thresholds
2,2 and 3,3. One ends there. The other appends four fresh labels
I,J,K,L with threshold three to stream two.

The first three rows must be paid. A third opposite purchase can
terminate the common prefix after row three. By then both labels have
already been paid. The short instance has distinct optimum two, by
paying just G and H. Fewer than two slots would leave both labels.
Buying three opposite slots by the fourth row therefore costs at least
five distinct units, above (1+√2)·2. Otherwise the same prefix choices
on the long instance force at least one extra payment. Reaching three
opposite purchases then costs at least eight deliveries in total.
Never reaching three pays all eight rows. Three opposite slots are
optimal by the same matching as above, and eight exceeds (1+√2)·3.

This argument concerns hidden abstract continuations. It is not a
lower bound for graph realizations or policies with length advice.
