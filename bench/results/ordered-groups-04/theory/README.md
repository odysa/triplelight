# When can ordered projection reuse one outer row?

A join can identify the matching groups without sorting their products. The difficulty is preserving the visible sequence when an order key is hidden or several witnesses contribute the same row. This note gives two answers for a specific emitter in TripleLight. The measured `visible` rule is exact when correctness must hold for **every** incidence relation on the same active sides within a prefix class. A stronger test is exact for **one observed** relation under the engine's four-field layout. The second test is a proposal checked in the finite model only.

## 1. Model and experimental modes

[SPARQL 1.1 §18.2.5](https://www.w3.org/TR/sparql11-query/) orders the full solutions before projection. The reference here expands all matched products, sorts by the complete key $K$ with the requested direction in each field, then projects. We compare the resulting sequence of physical identifiers including duplicates.

Consider one contributing partition with two bags of active witness occurrences. A matched group pair contributes its Cartesian product once. Every order field is present throughout one side, or throughout both with the same constant value. Each projected variable occurs in $K$. The experimental path requires bound IRI keys and injective lexical ranks on the identifiers it encounters. Consequently a full-key tie cannot expose a different projected row. The results below rely on these restrictions.

The outer side supplies the first varying field. The inner side is sorted on its fields in their relative order in $K$. A prefix is legal when none of its fields varies on the inner side. The chosen prefix is the longest legal one, ending immediately before the first field varying on the inner side. If the inner side is constant, use all of $K$. If both sides are constant either orientation works, subject to the size limits.

Fix one equal-prefix class $U$ of outer occurrences. For $u\in U$, let $M_u$ name the sorted inner positions paired with $u$. Each occurrence has its own position even when several rows are identical. Let $J$ be the union of these masks. The emitter visits $j\in J$ in sorted order, combines one fixed outer representative with inner position $j$, projects, and emits

$$
c_j=\sum_{u\in U}\mathbf{1}\{j\in M_u\}
$$

copies **before** advancing to the next position. Repeating a whole two-value list twice would give $a,b,a,b$ instead of $a,a,b,b$. The representative itself need not match every $j$. Its visible contribution must agree with that of every contributing outer row.

| Experimental selection | Requirement within each class | Copies per position |
|---|---|---|
| `mask` | Identical complete outer codes and identical masks | $\lvert U\rvert$ |
| `counts` | Identical complete outer codes | $c_j$ |
| `visible` | Constant projected outer fields and the dependency in §2 | $c_j$ |

These are values of `TL_GROUP_PROJECT` with `TL_BRIDGE=bits-few` and `TL_ORDERED_PROJECT=1` on eligible requests. All three produce the projected bag. The count-only change concerns multiplicity accounting. An admission failure discards tentative output and permits the general evaluation to retry. The order tests assume all other guards pass. The experimental implementation allows up to four key fields, four projected variables and 128 sorted inner occurrences.

**Why counts suffice for a fixed outer code.** Inserting the same outer fields into every inner key preserves its order. Each incident pair contributes once to exactly one $c_j$. Equal keys have equal projections. Across classes the prefix orders the products and both methods allocate the same number of rows to each class. This proves sufficiency without requiring identical masks.

## 2. The visible rule is exact for universal safety

Let $d$ be the first field of $K$ varying over $U$ on the outer side, or the end of the key when no such field exists. Let $H$ be the inner fields before $d$. Evaluate the dependency below on **only the live positions** $J$ of this class.

**Theorem 1.** For fixed occurrence bags $U,J$ and a legal prefix, the following statements are equivalent.

1. The emitter gives the reference sequence for every incidence relation on $U\times J$ with no isolated occurrence.
2. It gives the reference sequence on the complete product $U\times J$.
3. The projected outer fields are constant on $U$, and equal $H$ implies equal projected inner fields on $J$.

**Proof.** Statement 1 includes the complete product. Under statement 3, the fields before $d$ are either fixed or in $H$. Both methods therefore visit the same $H$ groups in the same order. Every position in a group projects to the same tuple. Summing its incidence counts gives the required multiplicity. This proves statement 1.

For necessity, a varying projected outer field already gives the wrong multiset on the complete product. Assume these fields constant. Suppose one $H$ group has two distinct visible values. In its sorted inner list, let $t$ be the length of the initial run of value $v$. The emitter starts this group with $t|U|$ copies of $v$.

In the full sort, let $S$ consist of the outer occurrences at the first directed value of field $d$. This is a nonempty proper subset of $U$. Every product from $S$ in this group precedes the products from the other outer occurrences. For each fixed member of $S$ the induced inner order is unchanged up to invisible ties. At most $t$ of its rows can occur before the first value different from $v$. The reference thus starts with at most $t|S|<t|U|$ copies. The group occupies the same interval in both methods, so repetitions of $v$ elsewhere cannot conceal this mismatch. If $d$ is the end of the key, $H$ already contains all inner fields. This proves statement 3. ∎

The proof uses the complete product as a witness. Computing it is unnecessary. The theorem also applies to all-or-nothing group incidences when the complete product is an allowed alternative. One fixed graph may realize a smaller family.

**Corollary for the universal rule.** Ignore representation limits. Lengthening a legal prefix splits classes, restricts their live positions and can only move $d$ later. Constancy and the dependency persist. Moreover if both sides vary, the reversed orientation has only constant fields in its legal prefix. Its single class must project constant values on the original inner side. Its dependency says the longest original prefix determines all original projected outer fields. Each class in the original orientation then has constant visible output. With at most one varying side, the chosen maximal prefix already fixes the outer code. Thus if any legal orientation and cut pass the universal test, the chosen ones pass.

**Implementation.** The visible patch accumulates the bitwise OR of the differences between each packed outer code and the leader, using XOR for each comparison. Any changed projected lane declines. Otherwise the lowest changed 16-bit lane identifies $d$. Equal $H$ positions are consecutive in the sorted live subsequence. Comparing adjacent live positions decides the dependency. An inactive inner row can matter to another class without invalidating this one.

For unequal masks both patches charge each contiguous block of identical masks once, adding its length to the selected counters. They reset touched positions when emitting. Uniform masks use their class length directly. Counting adds at most one update per incident product and the visible check visits at most one entry per active position per class. Scratch for the counts is 128 machine words plus constant metadata. Returning $N$ rows still requires $N$ row writes. In diagnostic traces, `runs` sums live-position counts across classes and `mixed` counts classes with unequal masks.

## 3. A fixed relation permits a sharper test

The complete-product condition is sufficient for one observed relation. It can reject a safe sparse case. At one fixed prefix, take hidden outer values 1,2 and projected inner values 1,2. The diagonal relation orders correctly. The opposite diagonal requires 2,1 but the emitter returns 1,2. Both have the same row and column totals. Separately retaining the totals loses the distinction.

**Theorem 2.** Assume the chosen orientation, its longest legal prefix and at most four fields. Reject a class with a varying projected outer field. Otherwise accept, subject only to the following test in the alternating case

$$
K=(g_O,a_I,h_O,b_I),
$$

where $O,I$ denote ownership, $h$ varies within the class and is hidden, and $b$ is projected. For each fixed $(g,a)$, form the support of the incident products on $(h,b)$. For a nonempty $b$ column let $L_b,R_b$ denote its minimum and maximum incident $h$ in the requested order. The emitter is correct on this instance **if and only if** for every adjacent pair of distinct nonempty columns $b<b'$,

$$
R_b\le L_{b'}.
$$

**Proof.** Every active outer occurrence contributes at least one product. A single representative loses any variation in a projected outer field. Other prefix classes cannot repair the resulting mismatch because the class boundaries have fixed positions. Otherwise only a varying hidden outer field followed by a varying projected inner field can matter, by Theorem 1. The first varying outer field precedes the first varying inner field. The maximal prefix fixes the former, and the latter belongs to the inner side. Hence the first outer difference inside the class can occur no earlier than field three. A later projected inner difference requires exactly the displayed four fields.

Both methods allocate the same interval to each $(g,a)$ even if these fields are hidden. In that interval the full sort visits increasing $h$, breaking ties by $b$. The emitter visits increasing $b$ with the exact column totals. The two sequences agree exactly when the reference never decreases in $b$. A decrease is a pair of positive cells with $h<h'$ and $b>b'$. The adjacent inequalities exclude all such crossings by transitivity. Equality of $h$ at a boundary is safe because $b$ breaks the tie. ∎

Pool every occurrence of an equal $(a,b)$ for this test while retaining its copies for output. For example, let the three positions have $b=1,1,2$ and sole neighbors $h=3,1,2$. Comparing just the two positions at the change of $b$ misses a crossing. For $h=2,1,3$ the first two positions can swap invisibly.

For identical masks the observed relation is complete on the live support and the tests agree. For mixed masks the support can be checked with extrema, or by the [word algorithm](#word-algorithm). Neither measured patch implements Theorem 2.

### Word algorithm

After sorting the inner positions, mark starts and ends of equal $a$ segments in words $S_a,E_a$. Do the same for equal $(a,b)$ segments in $S_{ab},E_{ab}$. Use the full domain $D$ of sorted positions, low bit first. For $B$ positions in a 128-bit word, shift an all-ones word right by $128-B$ to construct $D$ without shifting by 128. Within each segment the following operation marks every position from the first hit onward.

~~~text
fill(X, S, E):
    Y = X OR E
    return D AND (X OR NOT (Y XOR (Y − S)))
~~~

The end bit guards each segment against borrowing from its neighbor. Subtracting the starts toggles the low bits through the first one in each guarded segment. Complementing that XOR and restoring $X$ gives the desired suffix, including the case of an empty segment.

Within each $g$, process $h$ in reverse directed order. Group equal $h$ before updating the state.

~~~text
higher = 0
for each h level:
    current = union of masks at this level
    ends = fill(higher, S_ab, E_ab) AND E_ab
    seeds = (ends << 1) AND D AND NOT S_a
    if current AND fill(seeds, S_a, E_a) is nonzero: decline
    higher = higher OR current
~~~

The first fill marks the ends of $b$ classes hit at a strictly higher $h$. Shifting seeds the next $b$ class except across an $a$ boundary. The second fill therefore marks strictly larger $b$ in the same $a$ segment. A detected intersection is exactly a crossing. Given the directed sort orders, this check adds linear work in the two side lengths and constant word scratch for a single-word inner mask. A physical identifier order cannot substitute for the directed $h$ order.

## 4. What the tests distinguish

The dispatch example uses outer occurrences $(t_1,a0),(t_2,a0),(t_2,a)$, where the second component is $x$. Endpoint $a0$ reaches $z,z0$ and $a$ reaches $z,\beta$. Project the tag and reached value $y$. The example has six rows with two copies of $(t_2,z)$. In the tier variant $z0,z,\beta$ have low, middle and high tiers respectively. The tied variant moves $z$ to the low tier.

| Order after the tag | Mask | Counts | Visible |
|---|---|---|---|
| $y$ | Decline | Admit | Admit |
| $y,x$ | Decline | Decline | Admit |
| Tier, $x$, descending $y$, distinct tiers | Decline | Decline | Admit |
| Same order, $z$ and $z0$ sharing a tier | Decline | Decline | Decline |

In the last case the hidden $x$ puts the $z$ of $a$ before the $z0$ of $a0$. The reference for $t_2$ is $z,z0,z,\beta$ and the candidate is $z0,z,z,\beta$. Both copies must survive even when the bridge declines.

**Limits.** Exact agreement on one relation need not survive lengthening the prefix or fixing one orientation. For $(g,a,h,b)$ projecting $b$, the tuples $(1,2,1,1),(2,1,1,2),(2,1,2,1)$ yield 1,2,1 with an empty prefix but 1,1,2 with prefix $g$. For $(g,a,h)$ projecting $h$, tuples $(1,1,1),(1,2,2),(2,1,1)$ require 1,2,1. The usual orientation loses the visible difference within $g=1$. Reversing the sides with an empty prefix happens to work. A fifth hidden inner field can also separate identical visible values. Reversing the three positions in 1,2,1 preserves this sequence. Theorem 2 is specific to its layout.

## 5. Reproduction and scope

Run the [standalone verifier](verify.py) from this directory with Python 3.10 or later.

~~~sh
set -eo pipefail
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror verify.py | cmp - report.json
~~~

The [retained results](report.json) use explicit expansion, full-key sorting and projection for the sequence comparisons.

* **Counts.** All 74,954 sequences of masks of widths and lengths one through four, including zero words for arithmetic checks, matched direct column sums. A separate case uses position 127 and a block of 8,192 equal masks.
* **Universal rule.** For $2\times2$, $2\times3$, $3\times2$ and $3\times3$ occurrences the maximum widths are 4, 3, 3 and 2 respectively. Each field is constant or a one-sided binary assignment. Complementary assignments cover reversed directions. Every nonempty projected subset and every incidence matrix without isolated occurrences is checked. Among 21,560 key/projection instances, 4,362 had constant outer codes, 2,822 more passed the visible condition and the complete product refuted 14,376. Across 477,860 relation trials, 11,880 sparse cases agreed despite failing the universal test.
* **Prefix and orientation.** The corollary is checked structurally on 21,465 instances and 78,216 legal routes. These use the same binary model through width three at $2\times2$ and width two at $2\times3$, plus two alternating four-field input patterns at $3\times3$ with all 16 directions. The chosen route passed in all 18,217 instances where some route passed.
* **Observed rule.** The alternating panel covers one to three occurrences per side and also $2\times4$, all sorted $h$ tie patterns, all adjacent transitions of $(a,b)$ and every nonempty mask per outer row. Numbering $b$ can restart at a new $a$. Of 25,837 cases, 9,786 had constant $h$, 7,766 more passed the universal rule, 2,717 more passed the observed test alone and 5,568 failed. Both extrema and word tests agreed with the reference. The panel includes 11,220 cases with inactive positions.

These are finite checks of the ordered consumer. The model takes incidence as input. It makes no estimate of workload coverage, native execution time or graph traversal correctness.

**Context.** Functional dependencies and ordering are established tools in [order optimization](https://research.ibm.com/publications/fundamental-techniques-for-order-optimization) and [order inference within groups](https://www.vldb.org/conf/2003/papers/S25P01.pdf). [Aggregation and Ordering in Factorised Databases, Theorem 2](https://arxiv.org/pdf/1307.0441#page=7) studies compatible orders on factorized results. The claims here concern one representative with occurrence counts and the effect of projection on a bag sorted using hidden keys.

The following SHA-256 digests identify the two experimental patches reviewed for this note.

~~~text
ab146241a100978a618fced036f99f8311f4f4660d5bb76da482e92f2f7d7fa8  counts
66b7ddb9e35be25bfc40dbb1f6e74d36e90382cc409210e86ee424f3430e9f5a  visible
~~~
