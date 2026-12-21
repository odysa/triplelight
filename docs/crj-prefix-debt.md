# Recovering a paired probe allowance from paid prefixes

Consider the [fixed-order comparison](crj-paired-guard.md). Its allowance
counts every speculative advance, including ones the ordinary order has
since caught up with. A checkpoint can recover that budget. This is an
extension within the unit-cost, retained two-role model. It does not give
a faster operator by itself.

```mermaid
flowchart LR
  subgraph Before
    A[Compulsory prefix] --> B[Total inserted events]
    B --> C[Stop at one quarter of prefix cost]
  end
  subgraph After
    U[Retained paid prefixes] --> V[Replay ordinary obligations inside those prefixes]
    V --> W{Same ordinary position reached}
    W -->|Yes| X[Exact prefix distance and residual lower bounds]
    W -->|No| Y[Keep current safe bounds]
    X --> Z[Charge both tokens before each probe]
    Y --> Z
  end
```

## The checkpoint rule

Use the same deterministic tapes, ordinary obligations, compulsory cut
of cost $A$ and paired advances as in the fixed-order comparison.
Write $d$ for the ordinary vector and $q$ for the modified vector at the
same position in the ordinary order. Both vectors count suffix events
after the common cut. All data for the cut remain available. In
particular a proof bought early must be available at its ordinary
position. Let $S,T$ be final suffix costs.

Start with a distance bound $D=0$ and allowance $H=\lfloor A/4\rfloor$.
Insert a paired round only when the cell is unresolved and $D+2\le H$.
Increase $D$ by two for that round. Ordinary settlements leave the
bound unchanged. At any synchronized position replay the ordinary
prefix from retained observations alone. Stop immediately if the next
required advance lacks a purchased event. Such a failed replay changes
neither bound. Never infer the contents of the missing event. A
successful replay establishes $d\le q$ coordinatewise and permits

$$
D\gets\|q-d\|_1=\|q\|_1-\|d\|_1.
$$

A replay may be incremental. Once advanced, the shadow cursor never
has to move back. For this argument an implementation needs to retain
event order, including unsuccessful ends, and support proof tests on
the shorter prefixes. A membership set at the latest depth alone need
not suffice.

Let $b(d),b(q)$ be certified lower bounds on the additional paid work
remaining at each of those states. Zero is always valid. One option
counts a matching of still unresolved cells. Each needs at least one
new token on one of its two axes. Distinct matched cells have disjoint
axes. The matcher may use only a subset of unresolved cells. The
price of finding a matching is outside the event count. At a successful
checkpoint compute

$$
L=A+\min(\|q\|_1+b(q),\ \|d\|_1+b(d)),\qquad
H\gets\max(H,\lfloor L/5\rfloor).
$$

Only use lower bounds valid for *every* legal future order from that
state, including any further speculative steps.

## Claim

For any terminating execution of this rule,
$5(A+S)/6\le A+T\le 6(A+S)/5$. All zero costs agree exactly.
The same two-competitive injection against offline completion as in
the original comparison applies to the paid rounds.

**Proof.** After any insertion its two events increase the vector
distance by at most two. Each common settlement is nonexpansive.
Every accepted reset uses the true distance. Hence at termination
$|S-T|\le D\le H$. The allowance never decreases. If its maximum
came from the initial quarter, put $m=\min(S,T)$. The two-sided
completion injection gives $|S-T|\le m$. Therefore
$5|S-T|\le 4(A/4)+m=A+m$. If its maximum came from any replay,
both final costs are at least that replay's $L$, even when the two
suffixes later cross. Thus again $5|S-T|\le A+m$. Divide the
larger total by the smaller when it is positive. ∎

This also gives a parameterized form. For target factor $1+\epsilon$
with $0<\epsilon<1$, take the larger of
$\lfloor A\epsilon/(1-\epsilon)\rfloor$ and all
$\lfloor\epsilon L\rfloor$ observed so far. The proof replaces
$4|S-T|\le A$ in its first case by
$(1-\epsilon)|S-T|\le A\epsilon$.

## Independent finite check

The [checker](../bench/vldb/crj/rectangle_proof/debt.py) uses only
integer staircase thresholds. It imports no traversal or oracle code.
A monotone two-tape rule with terminal depth four is determined by a
weakly decreasing sequence of four thresholds in $[0,4]$, then zero.
This gives 70 rules. All 625 pairs of starting points per rule passed
the nonexpansion check. The distance shrank in 9,800 of 43,750 checks.

The next test forms every two-by-two product of depth-two rules,
$6^4=1{,}296$ grids. An already paid independent component supplies
the specified opening. Enumerate every distinct reachable state under
the rule, inserting any legal future pivot or settling the next ordinary
cell in row order. A branch with no insertion always remains available.
The checker knows the entire reference trace for assertions. It
replaces an online replay by the equivalent test $d\le q$ since
ordinary prefixes increase coordinatewise. No advance beyond the
actual frontier influences the controller.

| Opening | States | Terminal states beyond fixed allowance | Lower cost | Tied | Higher cost |
|---:|---:|---:|---:|---:|---:|
|4|6,552|36|0|36|0|
|6|11,450|1,318|136|1,126|56|
|8|37,299|2,646|240|2,286|120|
|16|62,942|1,692|84|1,204|404|

The last three columns compare with ordinary settlement for the
terminal states in the preceding column. State deduplication makes
these counts unsuitable for estimating the probability of improvement.
At opening 16 the additional states include more losses than wins.
The finite panel does not establish that every grid arises from BFS.
Replay, matching, possible Cartesian work, retention and memory costs
need separate measurements. The [receipt](../bench/results/crj-rectangle-proof/debt.json)
can be regenerated with `python3 -B -m bench.vldb.crj.rectangle_proof.debt`.
