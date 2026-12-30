# Exact certainty for every prefix

One block contains complete subject rows in order. Choose dᵢ distinct labels in each row and sort by object ID. Counts c(g) are keyed by label but may arrive in arbitrary order. Totals agree and the margins are feasible. There are no anchors, eligibility holes or positional side information. Put n=Σdᵢ, m=#labels. The prefix mass W(x) is the sum of the weights of the first x slots. We call it certain if it is the same in all legal fillings. Weights are exact and may be vectors.

The [whole-block experiment](../join-prefix-coverage-01/README.md) asks whether every cut is certain. Here we decide **each interior cut independently**, including when its enclosing row has uncertain boundaries. No feasible matrix is needed as input or computed by the algorithm.

## 1. Independent bands

Sort labels by descending count, breaking ties by ID. Write f(k)=Σᵢ min(k,dᵢ). At every tight cut k where the first k counts sum to f(k), each row contains exactly min(k,dᵢ) of those labels. This is saturation of a sum of individual upper bounds. Feasibility is precisely the Gale–Ryser inequalities and equal totals, by the unit label-to-row flow cuts in [Gale, §§2–3](https://msp.org/pjm/1957/7-2/pjm-v7-n2-p04-p.pdf#page=4).

For consecutive tight cuts a,b with s=b−a>1, let V be the s intervening labels and A all a preceding labels. Each active row with a<dᵢ<b contains A and chooses tᵢ=dᵢ−a labels from V. Smaller rows omit V. Rows with dᵢ≥b contain all of V. The variable matrix of this band has demands p_g=c(g)−#{i:dᵢ≥b}. Each row is active in at most one band and different bands are independent. Rows with tight degree d are forced to be the top d labels.

In the band put F(k)=Σ_active min(k,tᵢ), H(k)=#{i:tᵢ≥k}, Δ(X)=F(|X|)−Σ_{g∈X}p_g. Strict slack between consecutive tight cuts implies Δ(X)≥1 on every nonempty proper X. Thus 1≤p_g<#active rows and 1≤tᵢ<s. There are at least two active rows.

## 2. Switches involving any specified pair of active rows

Fix active rows i,j. On V connect two labels if some feasible band matrix supports a checkerboard switch on these two labels and exactly i,j. **This graph is connected.** The witnessing matrix may vary by edge.

To force a checkerboard on x,y, subtract one from each affected row and column demand and forbid all four cells to the residual flow. For a subset X of k labels, put v=|X∩{x,y}|. Each affected row of degree t loses min(k,t)−min(k−v,t−1) units of capacity and demand loses v in total. Hence the required lower bound on Δ(X) is

| v | Required slack |
|---|---|
| 0 | Number of the two row degrees ≤k |
| 1 | 1 |
| 2 | Number of the two row degrees ≥k |

At the empty and full sets the required slack is zero. By strict slack a missing switch has one of two obstructions.

* Both labels are in some L with Δ(L)=1 and 2≤|L|≤min(tᵢ,tⱼ).
* Both are outside some U with Δ(U)=1 and max(tᵢ,tⱼ)≤|U|≤s−2.

Every such L lies in every such U. Otherwise put q=|L∖U|≥1. The difference Δ(L)+Δ(U)−Δ(L∩U)−Δ(L∪U) is at least 2q. Indeed i and j each contribute q since their degrees are between the two sizes, the other rows contribute nonnegative amounts by concavity, and the column terms cancel. For q≥2 this is impossible. For q=1 the intersection and union are both nonempty proper sets, each with slack ≥1, again impossible.

No L contains a minimum-demand label z. If k=|L| and z∈L, the slack of L∖{z} implies p_z≥H(k)≥2. The remaining s−k labels each have demand at least H(k), while the remaining increments of F are at most H(k) and the last is zero. This implies Δ(V)≤1−H(k)<0. Complement the binary matrix for the dual fact that every U contains a maximum-demand label. The complement slack at X is the original slack at V∖X.

All missing edges are therefore internal to one of two disjoint proper subsets, the union of the L and the union of the complements of the U. All cross edges exist. This proves connectivity. Compare the separate result on connectivity of the space of matrices by interchanges in [Ryser, Theorem 3.1](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/4BE766CCFDF1704C196AA182C0C5EC88/S0008414X00044734a.pdf/combinatorial_properties_of_matrices_of_zeros_and_ones.pdf).

**Consequence.** If a band has mixed weights, every cut from the end of its first active row through the start of its last active row is uncertain, inclusive. Switch unequal labels between these two rows in a witnessing filling. All intervening entries stay fixed. This covers cuts strictly inside intervening rows too.

## 3. Exact test inside a single row

Fix a row choosing t variables. Among all feasible matrices choose one maximizing the sum of its selected object-ID ranks in this row. Call its selected variable set B⁺. Connect x∉B⁺ to y∈B⁺ if replacing y by x is feasible for this row. Every such exchange has x<y.

This exchange graph is connected. The difference from this representative to any other feasible matrix decomposes into alternating simple cycles. Each cycle at the row replaces one y by one x and can be applied separately. Therefore every feasible choice takes the same number of elements from each component of this exchange graph. The connected two-row switch graph of §2 rules out more than one component. This also shows B⁺ simultaneously maximizes every sorted row position since every alternative arises by paired replacements of larger elements by smaller ones. Define B⁻ dually.

Fix a local cut j with 1≤j≤a+t, and let z be the jth smallest label in A∪B⁺. Define P(j) to include

* Every variable g≤z. Each can occur in the prefix, by one exchange from B⁺ if needed. No variable above z can occur.
* Every forced h∈A present in the prefix for some choices but absent for others.

**The local prefix mass is certain iff P(j) has one common weight**, allowing the empty set.

Outside P(j), membership is fixed, so the condition suffices. For necessity collapse the exchange graph by mapping every variable >z to z, preserving all others. A boundary z in A is allowed as a new vertex when the collapsed suffix is nonempty. An exchange x<y≤z replaces y in the prefix by x. An exchange x<z<y replaces z by x. Exchanges with both endpoints above z give loops. Thus every nonloop edge of this connected image forces equality, in particular among all variables ≤z. Any forced h whose membership varies leaves the prefix on a path of cycle flips from B⁺ to B⁻. At that step a smaller variable replaces h in the prefix. Their weights must agree. This proves necessity even for vectors and possible coincidences of sums.

For a suffix reverse the ID order. The first active row contributes its prefix directly. At the last active row subtract the suffix from the known total across active rows. On a strictly intermediate active row §2 first requires the band to be uniform, so earlier active contributions are fixed and the local rule applies. Other bands are independent.

## 4. Calculate all thresholds from margins

For a row choosing t variables let ρₜ(X) be the maximum feasible number selected from X⊆V. Let Topₖ(v) sum the k largest entries of v. Then

```
ρₜ(X) = t − max_{0≤k≤s} [ Topₖ(p − 1_X) − F(k) + min(k,t) ].
```

To require at least u choices in X, funnel choices outside X for this row through one capacity t−u. For a source-side label subset Y of size k its available row capacity becomes min(k,t,|Y∩X|+t−u). The original cut inequalities already account for the first two bounds. The remaining inequalities reduce to the displayed maximum after grouping Y by size. Integer feasibility follows from integral capacities. The construction proves the formula without running a flow algorithm.

For forced h put q=1+# earlier forced labels in ID order. Its earliest and latest possible slot numbers, one-based, are

```
l(h) = q + t − ρₜ({g in V : g>h})
u(h) = q + ρₜ({g in V : g<h}).
```

Its prefix membership varies exactly on inclusive cuts [l(h),u(h)−1]. For variable g its first possible occurrence in a prefix is at

```
J(g) = 1 + #{h in A : h<g} + t − ρₜ({v in V : v≥g}).
```

This is the first j whose latest possible jth label is ≥g. Section 3 proves g is then supported. Reverse the order for the corresponding suffix threshold Jʳ.

**Batch computation.** For X growing by one ID-ordered label, keep D(k)=Topₖ(p−1_X)−F(k). Decreasing an entry of current value v by one reduces Topₖ exactly for k≥the current number of entries ≥v. A cumulative histogram gives this index and only that histogram cell needs decrementing. Maintain the maxima of D(k) and D(k)+k under suffix decrements in a lazy segment tree. The maximum in the rank formula is the larger of max_{k≤t}(D(k)+k) and t+max_{k>t}D(k). Two ID sweeps, forward and reverse, answer all requests.

## 5. Weight-independent equality constraints for every cut

Write Lᵢ for the slot count before row i and Rᵢ=Lᵢ+dᵢ. Let f,z be the first and last active rows of a band. Let g₁,gₛ be its minimum and maximum ID labels. Emit the following records, skipping self-pairs and empty intervals. Each requires equal endpoint weights at every cut in its inclusive interval.

| Label pair | Interval |
|---|---|
| g₁, g for each g∈V | [L_f+J_f(g), L_z] |
| gₛ, g for each g∈V | [L_z, R_z−Jʳ_z(g)] |
| h and g₁ for forced h in active row i≠z, or h and gₛ for i=z | [Lᵢ+lᵢ(h), Lᵢ+uᵢ(h)−1] |

A global cut is certain **iff every record covering it has equal endpoint weights**. The first two intervals encode the growing local support sets and the central ambiguity condition. The third handles displaced forced labels. Every displaced label coexists with at least one possible variable in the relevant prefix or suffix. Independent bands cannot hide each other's ambiguity, since either can vary alone.

There are at most 2(s−1) variable records per band and at most a per active row. Each band contains at least s variable slots because all p_g are positive. Hence the total E≤n+m, and E≤2n after omitting empty labels. Sorting, the rank sweeps and construction take O((n+m+r) log(n+m+r+1)) time and O(n+m+r) words for r subjects. Each new scalar target can test all violations with O(E+n) difference-array work after alignment. The [transposed sweep](PROOF.md) uses this criterion to evaluate a single target at a time.
