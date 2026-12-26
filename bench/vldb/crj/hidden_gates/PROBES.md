# What if the scheduler can inspect arbitrary neighbor lists?

One off-tape lookup breaks the [first construction](README.md#reproduction-and-independent-checks).
Here the scheduler gets up to b arbitrary vertex inspections for free,
adaptively interleaved with the paid deliveries. Each inspection returns
the **entire sorted incoming and outgoing lists** of the chosen label.
All labels, degrees, parameters and possible graphs are public. Only the
identity of the current graph is hidden. We compute the exact deterministic
and randomized worst normalized costs on a second graph family.

An inspection supplies planning information only. It cannot be used as a
delivery, cache credit or proof. Evidence still requires charged BFS
prefixes, including known cell hits and list ends. The two pure prices,
fixed-input expectation and E,U units follow the [original
model](README.md#observations-and-required-evidence). These are
unconstrained-work games. The fixed-capacity formulas in the first
experiment belong to its own family.

## Degree-preserving changes at disjoint labels

Retain n ≥ 2, h ≥ 1, C=2h+1, F=C+8, V=C+8n and G=F−2. Let L be odd
with L ≥ 4n−1. Number the alternatives 1 through n here. Code uses zero
through n−1. As before, the ordinary graph has joint optimum (nF,V),
each alternative has (L,L), and every demanded pair is negative.

1. Retain the ordinary sources sᵢ with paths through the common hub
   and private pᵢ→zᵢ→wᵢ. Give each i a separate decoy dᵢ→aᵢ. Each aᵢ
   points to the start of the same extra chain of ⌈L/2⌉ vertices.
   Alternative i swaps the two destinations at zᵢ and dᵢ. The first
   difference still arrives on forward delivery G. Exhausting all
   forward roots then costs L+1 more in both coordinates.
2. The ordinary chain into x₀=t has ⌊(nF+L)/2⌋ edges xⱼ₊₁→xⱼ.
   Define Dᵢ=L−2−4(n−i) and p=(Dᵢ−1)/2. A private chain of
   2(n−i)+1 vertices ends at qᵢ with an edge qᵢ→d′ᵢ. In alternative i
   swap the two destinations at xₚ₊₁ and qᵢ. The first differing
   reverse event has position Dᵢ. The remaining list end and incoming
   tail cost 2[2(n−i)+1] events. Thus every alternative ends exactly
   at L even though different reverse positions expose the change.
   Compare the returned identity to qᵢ. The degree alone may agree.

The swaps preserve every labeled in-degree and out-degree. For each
alternative exactly eight vertices have changed incident lists. Their
sets are pairwise disjoint because the splice positions p are two apart
and the shared extra chain has the same incoming edges throughout.
An arbitrary inspection on the ordinary transcript can therefore
distinguish at most one alternative. The tests compare every list and
the first differing event in every affected role.

The only changed edges in alternative i are shown below.

```text
                Ordinary                  Alternative i
 Forward        zᵢ ───→ wᵢ                 zᵢ ───→ aᵢ
                dᵢ ───→ aᵢ                 dᵢ ───→ wᵢ

 Reverse        xₚ₊₁ ─→ xₚ                 xₚ₊₁ ─→ d′ᵢ
                qᵢ ───→ d′ᵢ                qᵢ ───→ xₚ
```

## Reduction to ranks

Write t′=n−b, g=G/L, D₀=0, Aᵣ=Dᵣ/V and Tⱼ=j(j+1)/2. On any ordinary
run, fix the random seed. Let r count reached reverse positions Dᵢ,
clipped at t′, and put x=t′−r. The normalized excess above one is at
least Aᵣ. The reverse work is additional to the required forward cells,
or the ordinary long reverse alone suffices for this lower bound.

In the last j+b alternatives, at least min(j,x) differences remain
unseen by reverse and by inspections on that ordinary run. If x>0,
the ordinary run must exhaust all forwards. Each remaining alternative
is indistinguishable until its own forward gate returns. Reaching the
i-th such gate has already charged at least iG events, including the
differing event. The alternative must still exhaust reverse, or buy the
more expensive all-forward proof. Consequently the sum of normalized
excesses over the last j+b alternatives is at least g T_min(j,x).
This coupling handles arbitrary interleavings and adaptive inspections.

The deterministic answer is therefore

    1 + min over 0 ≤ r ≤ t′ of max(Aᵣ, g(t′−r)).

To attain it, inspect b distinct private z labels outside the first r
alternatives, test reverse through Dᵣ, then test the remaining x gates
in any order. A detected defect always leads to completing reverse using
any paid progress. If every test passes, finish all forward prefixes,
including those corresponding to the hints.

## Optimal randomization

Suppose every fixed input has expected excess at most g y. Define
qᵢ=Pr[x≥i] for 1≤i≤t′. The suffix bounds and the ordinary cost require

    1 ≥ q₁ ≥ … ≥ qₜ′ ≥ 0
    Sⱼ = ∑_{i≤j} i qᵢ ≤ min(Tⱼ, y(j+b))
    Aₜ′ − ∑ cᵢ qᵢ ≤ g y,       cᵢ = A_{t′−i+1} − A_{t′−i}.

If b=n, inspect every z and attain one. Otherwise all cᵢ are positive.
The following construction maximizes the saved cost ∑ cᵢ qᵢ at fixed y.

* Start with one block per i and rate cᵢ/i. While adjacent rates increase
  or tie, merge the blocks. Use total c divided by total i as the merged
  rate. Replacing the two rates by this weighted average shifts reward
  from later to earlier positions. Since q is nonincreasing, this gives
  an upper bound. Block-constant q attains equality in every merge.
* At each final block endpoint j let δⱼ be its rate minus the next rate,
  taking the last next rate as zero. Summation by parts now bounds the
  saving by ∑ δⱼ min(Tⱼ, y(j+b)). Assign this upper limit to Sⱼ at
  each block endpoint, with S₀=0. Between endpoints set q to the
  corresponding chord slope in T coordinates. The bound is a concave
  nondecreasing function of T because the inverse triangular function
  is concave and the minimum preserves concavity. Hence these slopes
  lie in [0,1], are nonincreasing and respect every intermediate limit.
* Solve Aₜ′−∑ δⱼ min(Tⱼ,y(j+b))=g y by crossing the increasing
  breakpoints Tⱼ/(j+b). The unique solution satisfies
  0<y<Tₜ′/(t′+b). At zero the left side is positive. At the other
  endpoint the choice qᵢ=1 achieves zero ordinary excess.

This uses a linear number of rational operations and storage in t′
for the value. Integer bit costs depend on the parameters. A matching
adversarial prior follows from the active terms where y(j+b)≤Tⱼ.
Give the ordinary graph weight g. For each active endpoint add δⱼ to
the weight of each of its last j+b alternatives, then normalize. The
ordinary loss uses cells and the alternatives use deliveries. Indeed
the inactive terms can save at most δⱼ Tⱼ each. Every active saving
δⱼ Sⱼ is covered by the weighted alternative losses through the suffix
inequality. The scalar root equation gives the lower bound g y after
normalization. The prior is independent of the draw.

### Realizing the fractional ranks with actual actions

Draw x with probabilities qₓ−qₓ₊₁ using sentinels q₀=1 and qₜ′₊₁=0.
Index alternatives in **reverse order** for this paragraph. The first
x+b are the ones outside the r reverse probes. Assign them b zero
ranks and positive ranks 1 through x. Zero means an inspection at z.
Positive ranks give the forward order. All other alternatives are
settled by reverse before any forward work.

Let m be the last index with q=1, possibly zero. Let e be the end
of the first subsequent constant block, and v=qₑ. Then 0<v<1.
There are no draws strictly between m and e.

* In any later block (i,j], when x≥j assign ranks i+1 through j to
  alternatives i+b+1 through j+b by uniform cyclic rotation. Otherwise
  this block is absent. Its unconditional mean per label equals
  qⱼ(Tⱼ−Tᵢ)/(j−i)=y since both endpoints bind.
* When x=m rotate all b zeros and ranks through m uniformly among
  the first m+b labels. For x≥e, distribute the first b zeros and
  ranks through e using a mixture of a whole rotation and a split
  rotation. The split puts the lowest m+b slots first and the highest
  e−m slots last, rotating within each part.
* Choose the split probability so that the last e−m labels have
  conditional mean y/v. This is possible because

      Tₑ/(e+b) ≤ y/v ≤ (Tₑ−Tₘ)/(e−m).

  Substitute v=[y(e+b)−Tₘ]/(Tₑ−Tₘ) and use
  Tₘ≤y(m+b) and y(e+b)<Tₑ. For m=b=0 the two means coincide and the
  whole rotation suffices. The late labels now have unconditional
  mean y. The other labels in this first part do too by symmetry and
  the tight total Sₑ=y(e+b).

The expected rank of every alternative, counting untested positions as
zero, is exactly y. The ordinary graph also pays the matching excess.
Thus the randomized value is **1+g y**. One shared uniform variate can
rotate every block by taking the floor of its product with each block
length. The checker expands the rational breakpoints of that variate
to verify all actions. This explicit expansion costs more than computing
or sampling the strategy.

## Limits, counterexamples and checks

For t′>0, using only r=0 and r=t′ gives an excess bounded by AB/(A+B)
where A=Dₜ′/V and B=g Tₜ′/n. If Dₜ′≥4Tₜ′ all rates pool into one block.
Indeed every proper prefix has saving 4j/V and average rate at most
4/V. The final mean is at least that large. The endpoint mixture is
then exact. Since AB<Tₜ′/n the excess is bounded by √(Tₜ′/n)/2.
For fixed n,b and growing h, choose odd L near √(GV Tₜ′/n). Pooling
eventually holds and the excess approaches this bound. In particular
a fixed fraction b/n below one still permits order √n loss. If only
order √n alternatives remain, this bound stays constant instead.

The two-action mixture can lose on shorter spines. With n=2,h=1,L=7
and no hints, the endpoint ratio is 718/583. The optimal mixture uses
r=0,1,2 with probabilities 7/81,7/81,67/81. Its ratio is 11/9. At
r=0 it tests the second alternative first. The adversary weights are
38/45,7/405,56/405 in ordinary, first, second order. With one free
inspection the value is 194/185. With two it is one.

```sh
python3 -B -m unittest bench.vldb.crj.hidden_gates.test_probes
python3 -B -m bench.vldb.crj.hidden_gates.advice_report
```

The exact small-game checker allows any vertex inspection between any
two paid events, including before the first. It groups actions yielding
identical partitions of the surviving input graphs, and omits probes
that convey no information. Its four checks visit 79,845 states in
total. Additional tests enumerate all 4,288 reduced pure actions for 144
small parameter choices and check larger rotations by actual paid BFS.
The n=128 scaling check evaluates arithmetic only.

The pooling method has classical [isotonic
precedents](https://doi.org/10.1007/BF01580873). Rank inequalities
are related to [scheduling polyhedra](https://doi.org/10.1007/BF01581271).
The repository already uses [pooled completion
bounds](../../../../docs/crj-shared-price.md#randomization-and-a-finite-first-hit-criterion)
and [ordered randomization](../../../../docs/crj-randomized-replay.md).
The claim here concerns the specified degree-preserving alternatives,
the suffix inequalities and their realization with b free inspections.
Allowing a list probe to skip required deliveries, reusing arbitrary
negative proofs, or revealing component IDs would change this model.
No graph-engine latency or memory result follows.
