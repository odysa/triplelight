# Counting ordered successor probes

A **union seek** at candidate rank `i` asks for the least outgoing ID at least `ids[i]`. Probe each of the `k` predicate arms once in order, stopping early only on equality at this bound. Take the minimum hit. For an off-domain hit, lower-bound it in the candidate array and try again. For an in-domain hit, consume it and continue at the following rank after any child call. The skip rule can advance the bound before *each* seek. Exhaustion or passing the last rank ends the scan.

Write `S` for union seeks, `P` for individual arm probes, `n` for candidate count. The archived `edge_seeks` counts the latter, subject to its counter width. All counts here use mathematical integers and only the SCC phase. They exclude domain construction, ID decoding, order restoration, output, and how storage answers a probe. Comparisons assume identical ranks, root and arm order, immutable lists and successful searches. Asymptotics allow unbounded indices in the model.

## Why G never takes more probes than K

K keeps each suspended cursor and a lowlink initialized to the active slot. An active hit can lower it to the target slot. A returning child that remains active propagates its lowlink. Active slot order suffices because older unresolved vertices retain their slots and closure removes a suffix. K skips when the current lowlink is zero. G skips when the top candidate root is slot zero. These are specific rules in these two builds.

**Claim.** G's sequence of (subject, hit ID or exhaustion) is a subsequence of K's, including off-domain hits. Each matched G bound is at least K's and each matched G arm count is at most K's.

Both rules skip only old vertices, so discoveries and child order agree. Both close the same components on return. Split every subject scan at child calls. Corresponding segments start with the same cursor and the same fresh set, fixed within a segment.

Whenever K starts a segment at lowlink zero, G starts with top zero. This holds at the tree root. Until G reaches zero, probes agree and any edge lowering K to zero also collapses G to zero. A collapse persists until a child call or return. A returning child cannot add a candidate root to the parent's previous stack. If the child propagates lowlink zero, G already merged it into slot zero. This proves the implication inductively over DFS events.

After divergence, each G bound is fresh or the protected tree root. K cannot skip across such a bound. A smaller off-domain hit moves K at most to that bound. Its first seek from at or below the bound reaching or passing it returns the same minimum as G, including exhaustion. Successive hits per subject strictly increase. This gives the ordered matching inside each segment. If K stopped early its hit equals its bound and reaches G's bound, forcing equal bounds. Otherwise K probed every arm. Hence both counts can only decrease.

Equal `S` need not mean equal `P`. For `p={0→{1,2,3}, 1→0, 2→{1,3}}` and `q={3→0}`, both make seven seeks. G starts higher at 2 and hits p exactly. G uses 11 probes, K uses 12.

## Fan with returned siblings

Take ranks `0,…,n−1` with `n≥3`. Predicate p links 0 to every other rank. Predicate q links 1 to 0, and each `i≥2` to `1,…,i−1`. All survive in one SCC. DFS depth is two but peak active length is n.

Both use `n−1` seeks at 0 and two at 1. At each later child the first hit reaches active slot 1. K retains lowlink 1 and uses i seeks. G collapses to zero and uses two, or one at the last child. Each first-arm exact hit saves one probe, so `P = 2S − exact hits`.

| Search | S | Exact p-first | Exact q-first | P at n=1,024, p then q | P at n=1,024, q then p |
|---|---:|---:|---:|---:|---:|
| K | n(n+1)/2 | n−2 | 1+(n−3)(n−2)/2 | 1,048,578 | 527,868 |
| G | 3n−4 | n−2 | 1 | 5,114 | 6,135 |

At 0, every child after 1 is exact. At 1, the return to 0 is exact. With q first, K also hits ranks 2 through `i−1` exactly at child i. The [fan table](../path-union-gabow-01/probes.tsv) checks these conditional counts in both interfaces.

## How large can the ratio be?

For fixed k, let `q = (k+1) − √((k+1)²−2)`. With `n>0`,

```text
P_K / P_G ≤ k + k q n.
```

The coefficient of n is sharp as n grows in the model. Counting union seeks alone sets k to one in this comparison, giving coefficient `2−√2` for any arm count.

**Charging argument.** For each subject with *strictly fewer union seeks*, take its first segment with a saving. Count E such subjects saving in the initial segment and T saving after a child. Let `m=E+T`. All earlier segments for that subject have equal seek counts.

* The initial seek is common. Each of these m subjects spends all k probes there. An exact hit at the tree root would lock both skip rules at zero for this subject, preventing any saving.
* The E subjects each use a non-child probe before divergence, merging into slot zero through an old positive slot. Each tree also uses at least one other non-child probe. If it has no such E, take a leaf's first seek. Otherwise the first merger into slot zero had to hit slot zero itself before a positive slot could belong to that block. This cannot be one of the E charges. Together with all discovery edges this gives `S_G ≥ n+E`, so `P_G ≥ n+E+(k−1)m`.
* Each E saving is at most `n−1`. A T subject resuming after child rank c has at most `n−1−c` remaining K seeks, since the lower bounds strictly increase. These c are distinct positive ranks. Thus `S_K−S_G ≤ m(n−1)−T(T+1)/2 ≤ nm−T²/2`.

Put `y=m/n` and `t=T/n`. Using `P_K ≤ k S_K` and `S_G ≤ P_G`, the ratio is at most

```text
k + kn (y−t²/2)/(1+ky−t).
```

For fixed t the fraction increases with y since `1−t+kt²/2>0`. At y=1 it is at most q by `q(k+1−t) − (1−t²/2) = (t−q)²/2`.

**Matching family.** Choose `2≤b<n` and `a=n−b`. The last predicate links 0 to 1 and 2, 1 to 0, each `2≤i<b` to all higher ranks and each `i≥b` to all positive ranks. Each earlier predicate has only `0→2` and `i→i+1` for `b≤i<n−1`. The predicates are distinct even where their lists agree.

After 1 returns, DFS descends through 2 to the last rank. From b onward each first hit reaches 1. G collapses and seeks the next fresh child if present. K retains lowlink 1 throughout the returning chain and finishes every dense list. The first two subjects cost four seeks together. The middle subjects cost one each in G and `n−1−i` each in K. The final a subjects cost `2a−1` in G and `a(n−1)` in K. In both searches exactly the edge to 2 at 0 and the a−1 dense child edges save the remaining arms when k exceeds one.

```text
S_G = n+a+1
S_K = 4 + a(n−1) + (b−2)(2n−b−3)/2
P   = k S − (k−1)a
```

Taking `b/n → q` gives `P_K/(n P_G) → k(1−q²/2)/(k+1−q) = kq`. The report's 1,024-rank separation examples give `[S,P]` from the formulas. Smaller instances are simulated. The compiled K index has a [finite capacity](SPACE.md).

## Both extremes of the union count are attainable

For either traversal, `n ≤ S ≤ n²` and `S ≤ P ≤ kS`. Each subject probes at least once and the rank bound strictly increases even across gaps. For the lower extreme, take a descending chain through all ranks with an outside source at its head and an outside sink below its tail. All subjects then exhaust on their first seek.

For the upper extreme use even candidate IDs `0,2,…,2n−2` and every odd sink through `2n−1`. Each of the first k−1 arms connects every candidate to every sink. The final arm links an outside source to 0 and follows the chain `0,2n−2,2,4,…,2n−4`, omitting repeated endpoints for small n. At 0 every earlier gap is probed while still fresh. Descent starts at the last bound. The remaining calls form an open chain without merges, so each tests every bound. At each bound either the final arm hits exactly or the next odd sink wins. This gives `P=kn²` with an empty answer for k≥2. For one arm combine the sinks and chain into that arm.

## Can a reverse index fix the worst case?

Even an adaptive algorithm using both directions needs **at least t²** probes on one empty instance with `n=4t` candidates. The oracle gives all vertex IDs, predicate endpoint domains and per-predicate in/out degrees for free. Each paid call asks one successor at a chosen vertex, lower bound and direction, for a predicate or the union. This excludes block reads, extra summaries and preprocessing that sees edges.

Let p contain all consecutive layer pairs `A→B→C→D`, each layer of size t. Predicate q links an outside source to A and D to an outside sink. In ID order, place pairs `(Bᵢ,Dᵢ)` then pairs `(Cⱼ,Aⱼ)`. Insert one distinct sink between consecutive pairs in the first half, reached from every A and C by p. Insert one distinct source between consecutive pairs in the second half, reaching every B and D by p. These guards lie outside the candidate set.

For each i,j replace `Aⱼ→Bᵢ, Cⱼ→Dᵢ` with `Aⱼ→Dᵢ, Cⱼ→Bᵢ`. The free information is unchanged. Only Bᵢ and Cⱼ now cycle. In an affected forward list at A or C, or reverse list at B or D, each pair contributes one ID. The alternative flips one ID inside one pair. Between pairs a fixed guard prevents the reply from depending on a second pair. For a fixed list and pair only one alternative flips it. Thus a base reply distinguishes at most one alternative. The base transcript must exclude all t². On this promised family, asking Aⱼ from Bᵢ for each pair also suffices.

With per-input error δ below 1/2, couple identical coins on the base and each alternative. Each pair of transcripts must differ with probability at least `1−2δ`. Summing gives expected base cost at least `(1−2δ)t²`. The guards matter. Without them, asking Aⱼ from Dᵢ for i<t returns Bᵢ₊₁ and can expose either of two adjacent flips.

## Same graph, different best direction

Remove the guards. Place the outside source and sink at the two extremes. Compare forward and transposed search **on the acyclic base**. The transpose is a hypothetical diagnostic. The selected Rust search uses forward edges. Each cell counts union seeks for either K or G.

| Candidate ID order | Forward | Reverse | Forward / reverse at t=32 |
|---|---:|---:|---:|
| A then B then C then D | 2t²+4t−1 | 4t | 2,175 / 128 |
| D then C then B then A | 4t | 2t²+4t−1 | 128 / 2,175 |
| B₁,D₁,…,Bₜ,Dₜ,C₁,A₁,…,Cₜ,Aₜ | 2t²+4t | 2t²+3t−1 | 2,176 / 2,143 |

In the first order A uses `2t−1` seeks together, B uses `t(t+1)`, C uses `t²`, D uses t. Only the first A visits fresh B vertices. In reverse, every subject needs one seek. Reversing the layer order exchanges the totals. Interleaving forces repeated probes in both directions. Forward, B and C each use `t(t+1)`, A and D each t. The first B visits C and D. Later B roots still encounter all C interspersed with fresh A bounds. In reverse, B visits A, then the first D visits C. Each such C starts at the first D, misses the earlier B and probes the later B plus exhaustion. Totals for A,B,C,D are `t,t²,t²,2t−1`.
