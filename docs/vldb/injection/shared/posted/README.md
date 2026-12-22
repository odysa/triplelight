# Posted factor prices for pair products

[Hidden prices](../README.md) can make the competitive ratio
unbounded even for pairs. This note studies the same one-time
factor charge when prices are public before probing. The algorithms
need only the signs of the observed answers to choose their next
probe. We give a polynomial-time policy and matching leading lower
bounds in two regimes. The analysis isolates the necessary charges
from the cost of discovering them.

```mermaid
flowchart LR
  subgraph "Hidden prices"
    A["Catalog plus query history"] --> B["Find universally necessary factors"]
    B --> C["Open safe labels or report a stall"]
  end
  subgraph "Posted prices"
    D["Graph and all factor prices"] --> E["Expose a cover via whole products"]
    E --> F["Construct overlapping search groups"]
    F --> G["Open free labels and neighbors of known positive centers"]
    G --> H["Choose a group by remaining price"]
    H --> G
    G --> I["Infer unopened zeros"]
  end
```

## 1. Scope and bounds

Take $n>0$ factors and no earlier observations. A label requests a
monomial on **one or two distinct** factors, possibly with powers.
Collapse parallel labels for the graph argument only. Unary supports
mark vertices and two-factor supports give undirected edges.
Every vertex occurs. The hidden factors are nonnegative reals.
The results also hold for nonnegative integers and for bits. Every
label succeeds. Every probe returns a complete scalar and exposes
all its factors. An exposed factor is free forever, including in
probes whose answers could already have been inferred. No separate
access to an operand is available unless a listed probe reveals it.
Prices are fixed before any random bits, strictly positive and
**independent in the model** of all hidden values. Normalize the
cheapest to one and let $\kappa$ be the maximum. The goal is
exact recovery of all answers. Cost counts first exposures only.

Set $a=2$ for unit prices and $a=2+H_n$ otherwise, with
$H_n=\sum_{i=1}^n 1/i$. Define

$$
 B_{\rm int}=\max_{\ell=1,2,\ldots} \frac n{1+\ell+n/(\kappa\ell)},
 \qquad B=\max_{s\ge 1} \frac n{1+s+n/(\kappa s)} .
$$

**Theorem 1.** A deterministic policy has competitive ratio at
most $a+B_{\rm int}$. A randomized zero-error policy has expected
competitive ratio at most $a+B/2$ on each fixed input.

Write $\lambda=\sqrt{n/\kappa}$. The relaxation attains its
maximum at $s_*=\max(1,\lambda)$, giving
$B=n/(1+2\lambda)$ when $\kappa\le n$ and
$B=n\kappa/(n+2\kappa)$ otherwise. The integer maximum is
attained at one of $\lfloor s_*\rfloor,\lceil s_*\rceil$.
The coefficients $1/2$ and $1/4$ in the deterministic and
randomized leading terms in $\sqrt{n\kappa}$ are sharp for
$\kappa=o(n)$. The factor of two also survives $\kappa\ge n$.
For $\kappa$ proportional to $n$ below $n$ and a noninteger
$s_*$ the randomized upper bound can have a rounding gap.
We do not claim an exact finite minimax ratio. Real powers in the
tuned policy use exact arithmetic in the analysis. Two simpler
policies use integer or rational arithmetic, detailed below.

## 2. Buying an observable vertex cover

For the actual answers, write $F$ for the union of positive
supports and $R$ for $F$ together with all vertices of
inclusion-minimal zero supports after deleting $F$. By
[the factor certificate](../README.md#2-the-offline-paid-set-is-unique),
the optimum pays exactly $\mathrm{OPT}=g(R)$, where
$g(S)=\sum_{x\in S}g_x$.

* Every unary vertex belongs to $R$ and every edge meets $R$.
* If $x\notin R$, each neighbor $y$ of $x$ lies outside $F$.
  Otherwise $xy$ would put $x$ in $F$ or have residual $\{x\}$.
  The zero $xy$ must have a contained minimal residual omitting
  $x$, necessarily $\{y\}$. Thus $y$ is zero by a unary or by
  a zero edge to some $z\in F$.
* Every vertex without a unary has a neighbor in $R$. The previous
  fact handles omitted vertices. For a positive vertex use a
  positive edge. For a vertex in a minimal two-factor residual use
  its partner. A singleton residual at a vertex without a unary
  uses an edge to $F$.

First choose all unary vertices. On edges missing them run
[weighted vertex cover by dual ascent](https://www.cs.princeton.edu/courses/archive/spring05/cos423/lectures/11approx-alg.pdf).
Start with zero edge charges. On any edge missing the chosen set,
raise its charge until the sum at one endpoint first reaches
that vertex's price. Choose all newly tight vertices. The total
dual charge is at most $\mathrm{OPT}$, since $R$ covers all
edges. On each charged edge at most one endpoint lies outside
$R$, so the price chosen outside $R$ is also at most
$\mathrm{OPT}$. For unit prices this chooses both endpoints
of a maximal matching beyond the unaries.

A chosen vertex with neither a unary nor a chosen neighbor cannot
be exposed on its own. Cover all these obligations by adding
outside neighbors. Their costs are the posted prices. Minimize
price per newly covered obligation at each step, the
[weighted greedy set-cover rule](https://pages.cs.wisc.edu/~cs787-1/Chvatal.pdf).
With $r$ obligations left the rule charges at most
$\mathrm{OPT}/r$ per new cover because $R$ supplies neighbors
for them all. Hence the extra charge is at most
$H_n\mathrm{OPT}$. This phase is empty under unit prices.

The resulting vertex cover $C$ **can be exposed** by probing
all labels internal to $C$. Every member occurs in such a label.
We have $g(C\setminus R)\le (a-1)\mathrm{OPT}$. Every remaining
vertex $x\in U=V\setminus C$ is individually exposable via an
edge into $C$, and $U$ is independent.

## 3. Overlapping groups with distinct mandatory sponsors

Use only edges crossing $C,U$. Find a maximum matching and a
corresponding minimum vertex cover $B$ of this bipartite graph
by [König's theorem](https://sites.math.washington.edu/~raymonda/Koenig.pdf).
For completeness, grow alternating paths from unmatched centers,
following unmatched edges toward $U$ and matched edges toward $C$.
If an unmatched outside vertex is reached, augment and restart.
Otherwise take unreached centers and reached outside vertices.
These cover every edge. The ends of each matched edge have equal
reachability. Unmatched vertices are excluded, so there is exactly
one cover member per matched edge. Since every cover meets each
matched edge, both optima are proved.

For each $b\in B$ form one group $G_b$. An outside member gives
$\{b\}$. A center gives $N(b)\cap(U\setminus B)$. Groups cover
$U$, can overlap, and number at most $n/2$.

Let $X=U\setminus R$, let $j$ count groups touching $X$ and put
$D_0=g(U\cap R)$. These are analysis quantities. Each group
touching $X$ injects into a distinct vertex of $C\cap R$.
For a center group use its own center. For a singleton use its
matched center, which lies outside $B$. Both are mandatory
as neighbors of an omitted vertex. Hence

$$
 j\le n/2,\qquad \mathrm{OPT}\ge j+D_0,\qquad
 g(X)\le\kappa(n-j).
$$

This use of the matching avoids charging two overlapping groups
to the same mandatory center. The grouping also retains the
following property of every cross edge $wt$ with $t\in U$.
One group containing $t$ consists entirely of neighbors of $w$.
Choose the singleton if $t\in B$ and $w$'s group otherwise.

## 4. Buying outside vertices

After exposing $C$, and after every purchase, repeat to closure.

1. Reveal every label using only exposed factors. Mark endpoints
   of revealed positives. Mark a center zero on a revealed unary
   zero or a revealed zero edge to a marked positive.
2. Buy every outside neighbor of a marked positive center.
   Let $P$ be the union of these neighborhoods, including any
   already paid vertices. Every member of $P$ belongs to $R$.

An unexposed $x\in U$ remains unsettled while some neighbor lacks
a zero mark. If no such vertex remains, every unopened label is
zero and the policy has recovered all answers.

Choose a group with some unsettled unexposed vertex. Buy all
its unsettled unexposed vertices as a batch, then close again.
Each group can be chosen at most once. Its score is
$d_b=g(G_b\setminus P)$. **Keep already exposed vertices in
the score unless they enter $P$.** This convention ensures
$d_b\ge g(G_b\cap X)$ throughout. The deterministic policy
takes the least score, breaking ties by a fixed order.
The randomized policy gives each candidate rate $d_b^{-p}$ and
chooses in proportion to rates, for $1\le p\le2$ fixed up front.

**Witness lemma.** Write $D=D_0-g(P)$. If $x\in X$ is still
unexposed and unsettled, each neighbor $y$ missing a zero mark
has a selectable group whose purchase marks $y$ zero. All
members of that group belong to $R$, and its purchase
decreases $D$ by at least its score.

**Proof.** By section 2, $y$ has a unary zero or an edge to
some $z\in F$. A unary would already mark $y$, so take such a $z$.

* If $z\in C$, it cannot yet be marked positive because $yz$ is
  a revealed zero. A positive label using $z$ must therefore
  be an edge $wt$ with $w=z$ and $t\in U$ unexposed.
* If $z\in U$, a positive edge $wt$ uses $t=z$ and $w\in C$.
  The vertex $t$ must still be unexposed. Otherwise $yt$ and
  this positive edge would have marked $y$ zero.

The vertex $t$ is unsettled since $w$ is positive. Use the
group containing $t$ inside $N(w)$ guaranteed by section 3.
Exposing $t$ reveals $wt$ and marks $y$ zero in either case.
All members lie next to $w\in F$ and thus in $R$. Closing adds
the whole group to $P$. This proves the lemma.

If $X$ is empty there is no outside excess. If $D_0=0$ the lemma
rules out any unsettled unexposed $x\in X$ from the start.
If $j=0$ then $X$ is empty since the groups cover $U$.
These cases need no division by $j$ or $D_0$.

## 5. Deterministic charge

Every chosen group buying any $x\in X$ has score at most $D_0$.
Indeed a witness was available at the decision point. If that
batch newly buys $\ell$ members of $X$, their total price is at
most $\min(\kappa\ell,D_0)$. Each such batch has a distinct
mandatory center in section 3. Across batches these values
of $\ell+1$ sum to at most $n$. For each batch,

$$
 \frac{\min(\kappa\ell,D_0)}{D_0(\ell+1)+n}
 \le \frac{\kappa\ell}{\kappa\ell(\ell+1)+n}
 \le \frac{B_{\rm int}}n .
$$

The first ratio as a function of $D_0$ peaks at $\kappa\ell$.
Summing gives excess at most $B_{\rm int}(D_0+j)$, proving
the deterministic bound including the initial charge in section 2.

## 6. Randomized charge

Put $\gamma=p/2$. Fix $x\in X$. Write $u_b=g(G_b\cap X)$ and
$L_x=\sum_{b:x\in G_b}u_b^{-p}$. The chance of ever paying $x$
from a closed state where it is unexposed and unsettled is at most

$$
 f(D)=\min\{1,\tfrac12 D^\gamma\sqrt{L_x}\}.
$$

Prove this by induction on the remaining purchases. When $x$
settles without exposure its future probability is zero. Otherwise
$D>0$ by the witness lemma, and only $f<1$ needs checking.
The total rate of choices buying $x$ is at most $L_x$.
Select one witness per unresolved neighbor of $x$ and remove
duplicates. Witnesses cannot buy $x$. Other choices that do not
buy $x$ cannot increase $D$. Thus it suffices to show

$$
 L_x(1-f)\le
 \sum_{i\ \mathrm{witness}}\frac{f-f_i'}{d_i^p},
$$

where $f_i'$ is the next bound for $x$, zero if settled.
This compares loss and gain before dividing by total rate.
Multiplying by $D^p/f$ makes the left side
$2\sqrt{D^p L_x}-D^pL_x\le1$. A single distinct witness settles
every unresolved neighbor and contributes at least one on
the right. With two or more, each contributes at least

$$
 \frac{1-(1-\alpha_i)^\gamma}{\alpha_i^p}
 \ge \gamma\alpha_i^{1-p}\ge\tfrac12,\qquad
 \alpha_i=d_i/D\in(0,1].
$$

Here concavity bounds the power by its tangent at one.
Each decrease is considered on its own transition. No
disjointness of witness groups is needed.

For the aggregate result note
$L_x^{1/p}\le \sum_{b:x\in G_b}1/u_b$. Weighting by $g_x$ and
summing over $X$ gives at most $j$. Applying concavity of
$t^\gamma$ with these vertex prices gives

$$
 \begin{aligned}
 \mathbb E[\text{outside excess}]
 &\le \tfrac12 D_0^\gamma \sum_{x\in X} g_x(L_x^{1/p})^\gamma\\
 &\le \tfrac12 (jD_0)^\gamma g(X)^{1-\gamma}
 \le \tfrac12(jD_0)^\gamma [\kappa(n-j)]^{1-\gamma}.
 \end{aligned}
$$

At $p=1$ this gives an additional ratio of at most
$\sqrt{n\kappa}/4$ using $2\sqrt{jD_0}\le j+D_0$.
At $p=2$ it gives at most $n/4$ using $j\le n/2$.
Both choices require only rational rates for rational prices.

For the tuned bound choose
$j_*=n/(1+s_*)$, $W_*=\kappa(n-j_*)$ and
$\gamma=W_*/(j_*^2+W_*)$ before seeing answers.
This lies in $[1/2,1)$. Maximizing the last bound divided
by $j+D_0$ over $D_0>0$ gives

$$
 \tfrac12\gamma^\gamma(1-\gamma)^{1-\gamma}
 \kappa^{1-\gamma}(n-j)^{1-\gamma}j^{2\gamma-1}
$$

at $D_0=\gamma j/(1-\gamma)$. Its maximum over real
$0<j\le n/2$ occurs at $j_*$, since the unconstrained maximizer
is $n(2\gamma-1)/\gamma$ and clipping gives $j_*$ in both regimes.

There $j_*D_0=W_*$ and the ratio is
$j_*W_*/(2(j_*^2+W_*))=B/2$. This proves Theorem 1.

If computed rates differ by a common scaling times individual
factors in $[1,1+\epsilon]$, the same argument replaces $L_x$
by $(1+\epsilon)L_x$ throughout. This costs at most
$\sqrt{1+\epsilon}$ on the outside excess. Mere rounding of
probabilities without a relative bound need not preserve this
guarantee.

## 7. A family forcing the leading terms

Take $h\ge2$ unit-price centers forming a clique, each with
$\ell\ge1$ private leaves of price $\kappa$. There are
$n=h(\ell+1)$ vertices. Every edge requests the product of
its endpoints and there are no other probes. Activate only one
center and one attached leaf, all other factors zero. The sole
positive edge is hidden. The optimum pays all centers plus
the active center's leaves, price $h+\kappa\ell$. The other
centers are forced zero by their edges to the active center.

On the all-zero transcript **every leaf edge must be probed**.
Any untested one could be the only positive. A deterministic
strategy meets an input with the positive leaf edge last in
its all-zero order. It exposes every wrong leaf before discovery,
at excess $\kappa(h-1)\ell$. This argument counts leaf probes
even when the center has not previously been exposed.

For a randomized strategy choose the hidden leaf uniformly,
independently of the coins. For every fixed terminating correct
coin sequence, list the first probes of the leaves in the
all-zero order. Every unordered pair of leaves at different
centers contributes exactly once to the sum, over hidden leaves,
of earlier wrong leaves. The average is $(h-1)\ell/2$.
Therefore some fixed input forces expected excess at least
$\kappa(h-1)\ell/2$. Correctness and termination almost surely
on the finite family suffice.

The deterministic extra ratio is at least

$$
 \frac{\kappa(h-1)\ell}{h+\kappa\ell}
 =\frac{n}{1+\ell+n/(\kappa\ell)}
   -\frac{\kappa\ell}{h+\kappa\ell}.
$$

The randomized lower bound is half this expression. Choose an
integer maximizing section 1. For general $n$ take
$h=\lfloor n/(\ell+1)\rfloor$ and attach leftover
vertices as additional leaves to one center. Keep all leaves at
this padded center out of the hiding distribution. They are
never mandatory on the resulting inputs. The lower expression
uses the unpadded $h(\ell+1)$ and loses at most one more
in extra ratio by counting $h-2$ wrong centers. Replacing the
unpadded size by $n$ in the fraction on the right also costs
at most one since its derivative in size is at most $1/(1+\ell)$.
Thus the lower bounds are $B_{\rm int}-O(1)$ and
$B_{\rm int}/2-O(1)$ respectively as $n$ grows. Section 1
follows because rounding $\lambda\to\infty$ to an adjacent
integer has vanishing relative loss, and $s_*=1$ when
$\kappa\ge n$.

## 8. Interpretation

The comparison to a cheapest sufficient proof is standard in
[priced information](https://www.cs.princeton.edu/courses/archive/spr04/cos598B/bib/CharikarFGKRS.pdf).
Here the object being learned is an entire vector of products.
Opening a label pays once for each of its operands, while only
the complete answer is revealed. The [separate measured comparison](../../../../../bench/results/wd-product-probes/shared/posted/README.md)
found almost no avoidable first uses in its WDBench subset.

The primal-dual cover, greedy cover and bipartite matching
steps are standard. The question here concerns the price of
learning **which** shared factors are unavoidable under
whole-product feedback. The argument links overlapping search
groups to distinct required centers, then charges randomized
discoveries by a potential on the remaining unavoidable mass.
The lower family can use the earlier
[RDF parity construction](../README.md#6-realization-in-a-single-rdf-graph)
with binary factors and disjoint variable scopes. This realizes
the answer pattern while fixing all two-position prefix counts.
It does not realize arbitrary posted prices as physical RDF
costs. The theorem excludes decomposing a product into unlisted
probes, sharing across different factors, price leakage from
answers, failures, priors and cache eviction.
