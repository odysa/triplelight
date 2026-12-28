# When is a shared traversal worth keeping?

A dependency service asks which applications can reach each changed supplier.
One forward search can answer several suppliers. One reverse search can answer
several applications. Across revisions the service can keep a few individual
answers, but validating them costs work. Pricing each pair separately can
charge the very same search many times. A fixed preference for one direction
misses sharing in the other.

**Result in the priced model.** Use a single maximum flow on the current
misses to decide how much to spend on each reusable answer. Allocate the
money promised to partly funded answers before making room for new ones.
The worst-case deterministic factor is **twice the cache width plus one**.
It is the same worst-case factor forced by individual requests alone, even
though this model lets the comparator share forward and reverse searches.

This is a replay model. No elapsed-time, physical-memory or engine-default
claim follows from the factor. The code works with distinct demand keys.
It needs the batch prices before making decisions.

## Contract

A key identifies a specific Boolean answer in one subscription. Keys can
share endpoints. A client resolves duplicates into occurrences after the
verdict is known. Admitting key $i$ costs a fixed $B_i>0$ and creates
one certificate. The offline service may prefetch any key at the same
charge. A hit is free. A build has no incidental benefit for other keys.
Releasing an entry costs zero. Initially both caches are empty.

The feasible family is fixed, downward closed and includes every singleton.
Let $d$ be the maximum size of a minimally infeasible set, or 2 if the
whole universe fits. Write $w=d-1$ for conflict width when a conflict
exists. With $K$ equal-sized slots and more than $K$ keys, $d=K+1$.
Count the whole reserved size even when an entry holds only a balance.

Each epoch first invalidates specified keys on both sides. A resident
remaining in the cache must pay its disclosed nonnegative maintenance
charge or be dropped before service. The comparator may also release it.
Maintenance does not create answers elsewhere. Then a batch of distinct
requests arrives. All residents can answer before any eviction. For
unanswered requests a service may build, or pay for any mixture of

- a forward scan covering incident requests at one left endpoint,
- a reverse scan covering incident requests at one right endpoint,
- direct service of a single request at price $a_i \le B_i$.

The direction copies are distinct even when their RDF terms coincide.
Prices are nonnegative, additive across chosen operations and can vary by
batch. Write $F(T)$ for the cheapest such cover of $T$. Charging direct
service at most the build price requires either such an operation or an
explicit allowance to compute and discard one answer within scratch space.
A build can answer immediately and be evicted later in the same batch.
There are no future credits for partially completed scans. Prices exclude
common output work. Adding the same nonnegative work to both costs
preserves the multiplicative bound.

## Online steps

Each occupied slot has credit $0<c_i\le B_i$. A trial reserves space but
does not yet contain a certificate. A resident does. Missing keys have
credit zero. Credits of trials are strictly below $B_i$. Drop an invalidated
slot of either kind. For a maintenance fee $m$ on a resident, evict it if
$m\ge c_i$. Otherwise pay $m$ and decrement credit by $m$. Trials pay no
maintenance because no answer has been retained.

1. Return all hits. Let $U$ be the remaining keys, and $c_i^0$ their
   initial credits. Connect the source to every left endpoint and every
   right endpoint to the sink at their scan prices. Give request arc
   $i$ capacity $q_i=\min(a_i,B_i-c_i^0)$. Retain each arc flow $x_i$
   of a maximum flow.
2. Process all existing trials in $U$ first. Increase each by $x_i$.
   On reaching $B_i$, pay $B_i$, convert to a resident and serve immediately.
3. For each remaining key $i$, spend up to $x_i$ to make room. While adding
   $i$ is infeasible, choose an inclusion-minimal infeasible subset of the
   occupied slots together with $i$. It must contain $i$. Subtract the
   minimum of the smallest old credit and the remaining budget from each
   *old* member. Debit that amount only once from the budget and stop
   draining when the budget reaches zero.
   Release zero balances. If room exists and money remains, reserve $i$
   and raise its credit with the balance. Convert and serve on reaching
   $B_i$. No over-capacity insertion occurs.
4. Rent the cheapest cover of every request still awaiting an answer.
   A key served and subsequently evicted has already been answered.
   Even an entrant that spent its whole budget making room still needs
   service if it never built.

The first minimum cut also supplies a valid rental plan after dropping
served keys. The reference code solves a second cut for the smaller
remainder, so it may pay less. It counts both as planning work outside the
price ratio. It uses augmenting paths, one arc per outstanding distinct
request and no persistent payload for trials. Greedy deletion from an
infeasible set yields a minimal conflict by downward closure. Every drainage
either exhausts the budget or frees at least one slot.

## Funding lemma

**Every subset is affordable.** For $T\subseteq U$, $x(T)\le F(T)$.
Incident flow through either endpoint cannot exceed its scan price, and
$x_i\le q_i\le a_i$. Sum these inequalities over any feasible cover.
In particular $x_i\le B_i-c_i^0$.

**The cheapest remaining rentals cost at most $x(U)$.**
Buy left vertices on the sink side of a minimum cut and right vertices on its source side.
An uncovered request crosses the cut, so its arc is saturated. If
$q_i<a_i$, this is an existing trial whose balance reaches $B_i$ in step
2. It is served before any drainage. Every other uncovered request can be
paid at its full direct price. The total is at most the cut capacity
$x(U)$. Immediate service before any later eviction matters here.

A counterexample to changing the order uses a one-slot cache, two keys of
build and direct price 2, scans costing 5, and one trial with credit 1.
The flow assigns 2 to the newcomer and 1 to the trial. Serving the newcomer
first can consume one unit clearing the old trial and leave a trial with
one unit. The other request then drains the new trial. Both answers still
need service costing 4 against funding of 3.

## Amortized bound

Set $\beta=2d-1$ and $\alpha=\beta-2$. For offline residents $O$ use

$$
\Phi=\alpha\sum_i c_i + \sum_{i\text{ trial}} c_i
   + \beta \sum_{i\in O}(B_i-c_i).
$$

It starts at zero and is nonnegative. We prove that the online payment
plus the change in potential is at most $\beta$ times the offline payment.

**Maintenance.** Process offline releases first. They only decrease
potential. A forced invalidation removes the offline term for that key
and any online credits. For a retained online resident outside $O$,
paying $m$ decreases potential by $\alpha m\ge m$. Eviction costs zero
and cannot increase potential there. If the key remains in $O$, maintaining
it costs at most $(1+\beta-\alpha)m=3m$ amortized. Eviction on credit
exhaustion costs at most $(\beta-\alpha)c_i\le2m$. Offline pays $m$ for
that key and $\beta\ge3$.

**Service at fixed offline end state.** For accounting, set the comparator
to its final set $O$ before the online service. A unit raising trial credit
increases potential by $\beta-1$ outside $O$ and by $-1$ inside. Conversion
removes exactly $B_i$ of trial potential and thus pays for the build.

For one unit spent on a conflict containing $s\le d-1$ old slots, each
lost credit contributes at most $\beta-\alpha=2$ to potential. If
$i\in O$, at least one of those old slots lies outside $O$ by feasibility,
reducing the bound by $\beta$. Dropping trial credit can only help. Thus
the increase is at most $2s\le\beta-1$ outside $O$ or
$2s-\beta\le-1$ inside. Including rental of at most $x(U)$ gives an
amortized cost at most $\beta x(U\setminus O)$.

**Offline releases, purchases and joint rents.** Let $O_0$ be the offline
set immediately before service. Moving to $O$ adds at most

$$
\beta B(O\setminus O_0) -
\beta\sum_{i\in O_0\setminus O}(B_i-c_i^0),
$$

where $B(S)=\sum_{i\in S}B_i$ and $c_i^0$ are the online balances
before serving any misses. The negative term cancels all charges on keys
that were hits for the comparator and were later released. The remaining
charged keys $T=U\setminus(O_0\cup O)$ cost at most $\beta F(T)$ by the
funding lemma. The comparator pays at least $F(T)$ in rentals or transient
builds besides the purchases in $O\setminus O_0$. These claims use
$a_i\le B_i$ and absence of incidental coverage from a build.
Summing over epochs proves the result.

## Why the factor cannot improve in this model

Restrict to $d$ keys in a minimal conflict, so every proper subset fits.
Use singleton requests with direct price 1, both scans priced at least 1,
build price $B$ and no maintenance.
At each phase choose a key currently absent from the deterministic
policy and request it repeatedly until it is built. A policy that never
builds loses without bound on a sufficiently long phase. After $n$ completed
phases totaling $R$ requests, its cost is at least $R+n(B-1)$.

Offline can retain the $d-1$ most requested keys and rent the remaining
one, giving $\mathrm{OPT}\le R/d+O(dB)$. It can instead evict the resident
whose next request is furthest in the future. With $d-1$ slots on $d$ keys,
after filling, each miss is followed by at least $d-2$ hit phases or the
end of the trace. Hence $\mathrm{OPT}\le Bn/(d-1)+O(dB)$.
Combining gives an asymptotic factor at least
$d+(d-1)(1-1/B)$. Take long traces and then increase $B$. This is a
worst-case class statement. A family admitting all keys has no minimal
conflict and is excluded from the lower bound.

## Trading worst-case protection against unnecessary work

Slow admission by choosing an integer $L\ge1$. Use threshold $H_i=L B_i$
instead of $B_i$ in the balances and in the minimum cut. Debit $L m$
credits to maintain a resident, evicting it if the debit would exhaust
its credit. Pay the original build and maintenance prices. For the
total cost $C$ of this algorithm over a trace and $F_0$ the total price
of recomputing all requests by the best cover in each batch, we have

$$
C \le \min\left\{ (Ld+d-1)\,\mathrm{OPT},
             (1+2/L)F_0\right\}.
$$

If every maintenance charge is zero, replace the second factor with
$1+1/L$. The protection is for the whole trace starting empty. A short
interval beginning with a nonempty cache can spend its earlier credits.

**Competitive comparison.** Let $\rho=Ld+d-1$. Multiply real charges by
$L$ and take the potential

$$
(\rho-L-1)\sum_i c_i + \sum_{i\text{ trial}} c_i
     +\rho \sum_{i\in O}(H_i-c_i).
$$

Raising one trial credit costs at most $\rho-L$ outside $O$ or $-L$
inside. Conversion removes $H_i$ of trial potential. For a drainage of
one unit the potential increases by at most $(L+1)(d-1)=\rho-L$.
When offline holds the entrant, subtract at least $\rho$. This pays the
scaled rental $L x(U)$. Charges on released offline residents cancel
because $x_i\le H_i-c_i^0$. Offline purchases cost at most $\rho L$
times their actual price in potential. The residual $\rho x(T)$ is at
most $\rho F(T)$ before applying the common scale factor. A retained
resident held offline costs at most $(L+2)Lm\le \rho Lm$ amortized,
and evicting it at exhaustion costs no more. If offline lacks that
resident the coefficient $\rho-L-1\ge1$ covers the payment.

**Recomputation comparison.** Assign potential $2c_i$ to a trial and $c_i$
to a resident. Each conversion drops it by exactly $L B_i$. Maintaining a
resident drops it by $L m$. No invalidation or drainage increases it.
Total funding in any batch is at most its ordinary cover price by the
funding lemma. Scaled rentals plus the increase from raising credits cost
at most $(L+2)x(U)$. With no maintenance charge, assign only $c_i$ to a
trial and zero to a resident. The same calculation gives $(L+1)x(U)$.

For example, $L=8$ caps the excess in priced work at 25% over recomputation
or 12.5% without maintenance. The weaker comparison against a clairvoyant
cache matters on a long stationary trace. No comparable latency bound has
been verified.

## Limits and context

The proof treats feasibility and planning as available operations. It does
not price solving a cut, collecting prices, building the incidence graph,
cache metadata, output conversion or distributed coordination. Actual
reachability searches often have unknown costs. They can populate several
certificates at once or stop at an early witness. The theorem does not
cover those effects. Deterministic here means that the input order,
conflict selection and flow tie breaks are fixed.

The singleton lower bound specializes the paging argument for paid rejection in
[Epstein et al.](https://doi.org/10.1007/s00453-013-9793-0).
The width is the parameter of
[Doron-Arad and Naor](https://arxiv.org/abs/2404.13334), who study
mandatory service. [Koufogiannakis and Young, §3](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
also model general cacheability constraints. Recurring cache costs appear in
[Khare and Young](https://arxiv.org/abs/1208.2724).
[Dong et al.](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf)
already use vertex covers of endpoint demands in a shortest-path setting.
[Hochbaum, §8](https://hochbaum.ieor.berkeley.edu/html/pub/EJOR-3var.pdf)
treats static vertex cover with penalties for uncovered edges.
[Chen, Lu and Zhang, Theorem 4](https://www.hongyangzhang.com/cooperative_games_aaai12.pdf)
give a related cost allocation for weighted bipartite vertex cover games.

The argument here addresses the interaction of discounted request
capacities with shared service, reservations, eviction and recurring
validation. The [price correction](prices.md) uses the same elementary
cut identity for a different purpose. These references do not establish
priority for either combination.
