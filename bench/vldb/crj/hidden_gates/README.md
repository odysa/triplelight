# A causal price gap with no offline tradeoff

Consider two costs of the same retained-prefix CRJ operator, delivered
events E and distinct oriented posting cells U. For each input write e,u
for their separate minima. The [previous square construction](../../../../docs/crj-posting-oracle.md#no-constant-simultaneous-guarantee-from-delivered-prefixes)
forces a large simultaneous ratio even with perfect foresight. Here **one
offline plan realizes both minima on every graph**. Nevertheless an
online policy can lose order √n where n is the maximum cell multiplicity.
We solve the expected cost and hard-cap games exactly on this family.

## Observations and required evidence

The operator knows its whole demand batch, family, parameters, labels,
all labeled in-degrees and out-degrees, and the ascending ID order rule.
The neighbor lists themselves remain hidden. It can
choose any interleaving of deterministic forward and reverse BFS tapes.
Only a root's next event can expose a new value for its cursor. One
neighbor or list end, including an empty list, charges one delivery.
A delivery also charges one cell unless that oriented key is already
pinned. Its key is (role, vertex, previous neighbor) with the same start
marker across roots of a given orientation. The policy cannot skip charged deliveries even if
their values follow from degrees or earlier purchases.

The required output includes a prefix certificate for every pair, even
when the family promise implies all answers are negative. Use ordinary
arrival or exhaustion with optional compatible meetings. There are no
cross-root seals or direct probes of later BFS items. A shared cache hit
can be served from memory but still advances one private tape. This is a
restriction on available evidence and its cost. It is essential below.

For an always-completing randomized policy evaluate, on each fixed input,

    max(expected E / e, expected U / u).

The adversary fixes the input and price independently of the realized
coins. This is the maximum ratio over nonzero nonnegative linear prices
because the same offline plan attains (e,u). A deterministic or randomized
offline policy has ratio 1 in every case. The alternative cap game allows
explicit refusals and fixes a single absolute cap across the family.

## One ordinary graph and n alternatives

Take n ≥ 2, h ≥ 1 and odd L ≥ 3. Demand every source sᵢ to a single
target t under one predicate and positive closure. All names below are
distinct except where identified. All edges have the same predicate.

* Each sᵢ has neighbors a then pᵢ. The common a has h sink neighbors.
  Each pᵢ points to zᵢ, and each zᵢ points to a private sink wᵢ.
  A decoy d points to the head of a separate chain of 1+⌈L/2⌉ vertices.
* Put x₀=t. A chain xⱼ→xⱼ₋₁ runs from j=(L−3)/2 down to 1.
  At its far endpoint x put a single incoming edge from the last
  vertex of a separate chain of 1+⌈nF/2⌉ vertices, where F=2h+9.
  A fresh vertex q points to a second decoy d′.
* This is the ordinary graph. Alternative j swaps the destinations
  of the outgoing edges of zⱼ and d. It also swaps the destinations
  of q and the last vertex of the long chain pointing into x.

Thus the entire labeled degree table and endpoint IDs are invariant.
The two regions remain disjoint DAGs. No walks or meetings can settle a
pair positively. A complete allocation must exhaust all forward roots
or the single reverse root.

Write C=2h+1, G=F−2 and D=L−2. In a forward BFS the root takes three
events, a takes h+1, pᵢ takes two, and the h shared sink ends precede the
first event at zᵢ. Its differing edge, when present, arrives at rank G
**including the paid probe itself**. Two more events finish the ordinary
root. The C shared cells are the a list and its sink ends. All eight
remaining cells per root are private. In reverse the two graphs first
differ at rank D. Two further events finish the short traversal.

| Graph | All forwards (E,U) | Reverse (E,U) |
| --- | --- | --- |
| Ordinary | (nF,C+8n) | both L+2⌈nF/2⌉ |
| Alternative j | (nF,C+8n) plus 2⌈L/2⌉ on both | both L |

Hence all forwards are jointly optimal in the ordinary graph, and reverse
is jointly optimal in every alternative. Set V=C+8n.

## Tight expected-cost game on this family

Put A=D/V and B=(n+1)G/(2L). The best deterministic worst-case ratio
is 1+min(A,nG/L). The best randomized one is 1+AB/(A+B).

Fix the coins and follow the ordinary execution. Let Q mean that it pays
the D-th reverse delivery. On Q it uses at least V+D cells. Either it
also exhausts all forwards, or the full long reverse alone costs at
least that much. Otherwise it must reach every forward gate at rank G.
Their order is a permutation. In alternative j, the history immediately
before j's gate is identical. The return can differ only after paying
for that event. If its rank in the permutation is i, at least iG forward
deliveries are now sunk. Completion costs at least L+iG deliveries by
either route in the table.

For deterministic play choose the last gate if Q is false. For randomized
play let p be the probability of Q. The ordinary ratio is at least 1+pA.
Average the delivery ratios over the n fixed alternatives. Every
permutation has mean rank (n+1)/2, so some fixed alternative has ratio at
least 1+(1−p)B. There is no choice of graph after observing a coin.
Equalizing these lower bounds gives the stated randomized value.

The following two policies attain the bounds. They use the known family
and the degree of a returned neighbor to identify the branch.

* Test reverse through D. A predecessor of positive in-degree signals
  the long chain. Then exhaust all forwards. Otherwise finish reverse.
* Probe the forward roots up to G one at a time. A returned neighbor with
  positive out-degree signals a defect. Then exhaust reverse. If no defect
  appears, finish all forward roots.

For deterministic play take the better worst case. For randomized play
take the reverse test with probability B/(A+B), otherwise test in a
cyclic order with a uniformly random starting index. Every fixed gate
has a uniform rank under this rotation. On the ordinary input the extra normalized
cell cost dominates. On alternatives, all extra delivery costs dominate.
Thus the lower bounds hold with equality.

For fixed n and large h, G/V tends to one. Balancing D/V with bG/L
chooses odd L near 1+√(1+bGV). The deterministic tuning takes b=n,
giving excess tending to √n. The randomized tuning takes b=(n+1)/2,
giving excess tending to √((n+1)/8). These are separate tunings. Their
corresponding upper limits follow from (D/V)(bG/L) < b. Letting n grow
gives the square-root separation. The existing [weighted policy](../../../../docs/crj-posting-oracle.md#a-simultaneous-guarantee-with-known-sharing-bound)
supplies the order-matching general upper bound.

## A fixed absolute capacity

Charge P=dE+cU for fixed nonnegative integral prices, at least one
positive. Treat this as a pinned, monotone arena. Every delivered event
keeps d private units and every distinct cell keeps c shared units. Fix
the same absolute limit K for all graphs. The optimal ordinary and
alternative costs are Pg=dnF+cV and Pb=(d+c)L. Define

    K₀ = max(Pg,Pb)
    K₁ = Pg + max(0, Pb−2n(d+c)).

Offline can complete all graphs exactly from K₀. The threshold for sure
online completion is K₁. Below K₀ the best worst-case success probability
is zero. From K₁ it is one. At any intermediate K put

    k = max(0, floor((K−Pb−cC)/(dG+6c))).
    optimal worst-case success probability = n/(2n−k).

Indeed the forward test needs only Pg on the ordinary graph and
Pb+cC+i(dG+6c) on alternative j at rank i. By the i-th gate it has
delivered iG events and bought the common C cells plus six private cells
per tested root. The largest of these costs and Pg is K₁.

Conversely, fix coins yielding ordinary success below K₁. Reaching D on
reverse would cost at least Pg+(d+c)D = Pg+Pb−2(d+c), greater than K
in this regime. So all n gates must be tested. On alternative j the same
coupling forces the stated rank cost, or all forwards costing at least
Pg+Pb. Hence at most k alternatives succeed on those coins. If ordinary
success has probability z, average alternative success is at most
1−z+zk/n. The smaller of these two bounds is at most n/(2n−k).
Run the uniformly ordered forward test with this probability and the
reverse test otherwise. Refuse before any over-budget delivery. This
attains the two bounds simultaneously.

With n=5,h=7,L=85 and d=c=1 both offline costs are 170. The online
threshold is 320. The optimal worst-case probability is 1/2 at 170
and 5/6 at 319. More generally with n,d,c fixed and h increasing, choose
odd L within one of Pg/(d+c). Then K₁/K₀ tends to two. The usual
fixed-price factor-two policy suffices with twice the optimal capacity
because charges stay pinned. Thus less than two cannot guarantee
completion in this model, even allowing randomization with sure success.

## Reproduction and independent checks

```sh
python3 -B -m unittest discover -s bench/vldb/crj/hidden_gates -t .
python3 -B -m bench.vldb.crj.hidden_gates
```

The policy drives the reference cursor. Every attempted delivery checks
the pinned charge before advancing. A refusal retains its incurred costs.
The test checks every rotation and every fault position without Monte
Carlo sampling. The independent checker generates BFS words directly
from sorted adjacency and uses the scalar cuts to verify (e,u).

For five tiny fixtures, an observation tree searches every possible next
role. Its state consists of surviving graphs and the vector of paid
prefix positions. These determine every observed word, allowed action,
charge and certificate. Choosing a role partitions the survivors by
returned value and exhaustion flag. The tree includes interleavings
that stop at any individual delivery, even inside the common hub.

The deterministic game minimizes the maximum terminal ratio. For the
randomized lower bound put mass B/(A+B) on the ordinary graph scored
in cells and split the remaining mass uniformly among alternatives
scored in deliveries. Each policy's worst ratio dominates its weighted
average. The recursion minimizes the sum over distinguishable outcome
branches, with the prior masses applied at the leaves. At intermediate
K give the ordinary graph weight n−k and each alternative weight one.
Maximize successful weight over actions and divide by 2n−k. Under this
prior the worst-case completion probability cannot exceed that average.
Branches over K can never succeed because charges are monotone. Both
prior bounds match the actual policy mixtures across 186,371 distinct
states summed over the five fixtures. This is a finite test of the
proof, independent of its reduction to gate orders.

For n=5,h=7,L=85 the complete input controls have the following
worst normalized costs. The existing meeting schedulers use the same
cursors and respectively the price vectors (cell,delivery) of (0,1),
(1,0) and (3,1). A control can exceed two on this simultaneous objective
while meeting its guarantee at its own scalar price.

| Control | Ratio |
| --- | ---: |
| Delivery price only | 34/11 |
| Cell price only | 46/17 |
| Weighted | 43/17 |
| Test reverse | 138/55 |
| Test forward in fixed order | 38/17 |
| Optimal mixture for this family | 15749/10520 |

The family-specific policies receive parameters and a structural promise.
The existing controls do not exploit that promise. These figures check
the work model on generated graphs. They provide no evidence about
engine time, physical pages, RSS or production admission. The pinned
capacity excludes queue metadata, planning memory and allocation
overhead. Evicting state, borrowing prefix proofs, or learning the input's
own optimum before scheduling changes the game.

**Falsification.** The base construction is weak against arbitrary
adjacency access. One free direct probe of the publicly fixed reverse
splice vertex x reveals its predecessor. That predecessor's in-degree
identifies which side attains both minima. This breaks the obstruction
even if the probe can guide scheduling only and cannot itself supply the
required certificate. The tests demonstrate this explicitly.

## Relationship to prior work

The factor-two fixed-price upper bound uses standard sparse covering
ideas from [Koufogiannakis and Young](https://arxiv.org/abs/0807.0644).
The use of an input distribution for a randomized lower bound follows
[Yao's principle](https://doi.org/10.1109/SFCS.1977.24).
[Mastin, Jaillet and Chin](https://arxiv.org/abs/1401.7043) study
pure and mixed minmax regret. Subtracting one from our normalized
score yields regret after scaling each pure objective to optimum one.
Here the graph itself remains hidden behind a paid observation process.

The repository already treats [degree-preserving hidden
positions](../../../../docs/crj-shared-price.md#randomization-and-a-finite-first-hit-criterion),
[prices for shared postings](../../../../docs/crj-posting-oracle.md)
and [replay under live-event eviction](../../../../docs/crj-eviction.md).
The distinction tested here is causal loss with coincident offline
minima, plus exact completion probabilities under a common fixed
pinned cap. Priority for these special cases remains open.

See the [free incident-list probe extension](PROBES.md) for a second
family that permits arbitrary planning inspections.
