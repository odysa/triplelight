# Saturation can precede the first posting read

A price that stops increasing at a known cutoff permits many search roots to share one balance. With cutoff $m$, the [proof](saturation-proof.md) gives a logical bill at most $1+\sqrt m+1/Q$ times the offline prefix optimum for any common normalized nondecreasing concave price flat after $m$. The experiments below check scheduling and answers. They measure neither query latency nor physical I/O.

The key distinction is between finishing virtual payments and obtaining a posting reply. The two events can coincide even with just two roots in each direction. An implementation must test the cached reply's paid flag on **every winning delivery**, including saturation and zero-tick bids.

## Reproduce

Run with Python 3.12 or newer and Node.js supporting ES modules and BigInt, from the directory containing these files.

~~~sh
node --single-threaded saturation.mjs | cmp - saturation.json
node --single-threaded saturation.mjs --trace | cmp - saturation.tsv
python3 -IB saturation_oracle.py | cmp - saturation_oracle.json
~~~

The [graph runner](saturation.mjs) fixes the edges, demand order and witness rule. The [pricing reference](saturation_reference.mjs) retains the full payment history and all overlap intervals. It checks ceilings against integer squares and checks signed credits in the quadratic field with BigInt. At fixed comparator count the greatest credit losses form the worst local subset. Additional unserved comparator occurrences cannot decrease the allowance.

## Graph controls

All vertices are positive integers in one directed relation. Visit neighbors in ascending order, charging a reply for every edge and explicit list end. A paired search accepts direct arrivals and exhaustion. A meeting search also accepts a vertex reached by positive walks from both roles. Check every output against an independent fixed point of nonempty paths.

| Case | Rule | Bids | First reads | Deliveries | Saturations | First reads at saturation |
|---|---|---:|---:|---:|---:|---:|
| small | Paired | 22 | 25 | 29 | 4 | 1 |
| paired | Paired | 32 | 34 | 41 | 7 | 1 |
| meeting | Meeting, extended branches | 41 | 41 | 50 | 9 | 1 |
| early | Meeting, original branches | 30 | 35 | 42 | 7 | 0 |
| positive | Paired, direct hit | 21 | 31 | 35 | 4 | 1 |
| bad-cache | Deliberately broken | 33 | 35 | 43 | 7 | 0 |

First reads include list ends. The broken run has 36 first deliveries and skips one required read. Its arithmetic counters still record one first delivery at saturation. The two controls below use $Q=65,536$, $m=2$ and $A=27,146$.

**A tie on ten edges.** Give source 1 neighbors 3 and 4, source 2 neighbors 3 and 5, and vertex 3 neighbors 9 and 10. Add $4\to6$, $5\to7$, $8\to6$, $8\to7$. Process $(1,6),(2,7),(1,7),(2,6)$ in order. Only the first two demands are true.

Source 1 buys $3\to9$ in a tie. Source 2 repeats it for $A$ ticks against the reverse reply $5\to7$. The reverse reply finishes after another $Q-A$ ticks, leaving that much reserve contribution from source 2 on $3\to10$. On bid 10, source 1 spends $A$ ticks to drain that reserve and $A$ more to activate with full claim. Personal completion, saturation and first purchase coincide. Bid 16 serves source 2 from cache for zero additional ticks.

**Strictly before personal completion.** In the paired case, sources 3 and 4 both reach 5. Its four neighbors are 11 through 14. The demands are $(3,8),(4,9),(3,9),(4,8)$. Only the first two are true. Source 3 buys three shared replies before reverse arrival at 3. Source 4 spends $3A$ on their repeats. After one full reverse reply, $B=3A-Q=15,902$ ticks have been paid toward the next reverse reply. That reply completes after another $Q-B=49,634$ ticks, parking source 4 on $5\to14$.

On bid 15, source 3 drains the remaining $B$ ticks against a fresh reverse reserve. Both overlaps are available, so the position claims $Q$ and saturates after another $A$ ticks. The winning private payment of 27,146 falls short of the personal target of 35,097. The reply 14 is still unread until that bid. Source 4 resumes at zero cost on bid 23.

The initial attempt to use this same graph for meetings failed to reproduce the split. Common vertices resolve both positive pairs too early. The _early_ case preserves that result. Replacing $3\to6$ and $4\to7$ by $3\to15\to6$ and $4\to16\to7$ delays the meetings. The first read again occurs on bid 15, and the parked replay occurs on bid 27.

## Exact offline comparison

The [Python oracle](saturation_oracle.py) builds every FIFO prefix from a separate graph specification. It checks the taped replies and witness order, then enumerates all four prefix lengths, including zero, on each correct case. It rejects the broken run at bid 15. Across five cases it checks 194,976 assignments, of which 9,242 certify the full demand set.

| Case | Distinct positions, online / optimum | Deliveries, online / optimum |
|---|---:|---:|
| small | 25 / 13 | 29 / 14 |
| paired | 34 / 18 | 41 / 20 |
| meeting | 41 / 22 | 50 / 24 |
| early | 35 / 18 | 42 / 20 |
| positive | 31 / 17 | 35 / 22 |

With two roots per role these are the two endpoint prices. Any admissible price is a convex combination of them. For each feasible prefix assignment both bills are affine in that weight, so the worst ratio over prices and assignments occurs at an endpoint. The [oracle output](saturation_oracle.json) gives the minimizing prefixes, ordered by source then target in first-appearance order.

Comparing _early_ with _paired_ on the same graph reveals a regression. Early meetings save two bids but buy one extra position and one extra delivery. Both offline optima happen to agree. Each ratio uses the oracle for its own proof rule.

## Negative controls

* In _positive_, the newly saturated posting $5\to14$ settles $(22,14)$. Seven other incoming vertices delay the reverse search. Treating a saturated but unread posting as an end loses this true answer in _bad-cache_. All local pricing checks still pass. Graph correctness is an independent obligation.
* At $m=2$, $Q=103$, a parked contributor paid 100 reserve ticks before another copy drained the position. Its first read can then occur in a zero-tick bid. Removing the clipping rule yields local delivery slack $-99+70\sqrt2<0$ even with the rounding tick. This refutes that local certificate only.
* Integer rounding can saturate on a partial claim. For $m=10$ and $Q=65,536$, $T(Q-1)=A=141,708$. Testing only for $F=Q$ misses this transition.

## Reading the evidence

[saturation.tsv](saturation.tsv) records all 179 bids. The two roles supply a root and a key consisting of the expanded vertex and predecessor. A predecessor of zero denotes the start. The increments column gives individual step durations. Reserve, activation, delivery, fresh and saturated masks use bit zero for forward and bit one for reverse. Fresh identifies a winning key without a prior reply, including the intentionally skipped read. Saturated marks winning heads at saturated positions. Values use $-1$ for idle and zero for a list end.

[saturation.json](saturation.json) includes two tracked deliveries per case. Each watch row gives the bid, reply, duration, true reserve contribution, personal private payment, personal target, claimed ticks, saturation flag and fresh flag. The additional deterministic matrix contains 480 synthetic histories, 44,280 bids and 821,840 local inequalities, including families of up to 32 copies. Its 64-bit fingerprint is 0a2e0adf272e836d. This samples histories and checks every local subset size within each history. Some schedules may have no graph realization.
