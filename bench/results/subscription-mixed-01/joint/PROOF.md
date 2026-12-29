# Which positions must share a capacity check?

## Model and result

Use the [historical schedule and tariff](../../repeated-subscriptions-01/MODEL.md)
at capacity K = 64 words. Indices start at zero. The gap numbered t follows
batch t. Gap 319 on roster 29 is the final empty gap. A stay, identified
by its source request ordinal, runs to the next request for the same word
and covers exactly the intervening gaps. A stay crossing the update is
eligible only when the word is unchanged. Write Lₜ for load at t, and C
for the minimum bill for a given set of stays. Capacity is the only
relaxed requirement.

A column history is the complete set of stays in that column across
both editions. Any choice of an eligible history for each column assembles
into a history before the capacity checks. On roster 29 the width is
228 and a batch requests at most five words in any word row. Direct
service for those words costs at most 10, so the full-row offer costing
229 is redundant. Column service, writes and validation all add over
columns. Hence the column history distributions determine the expected
bill and the expected load at each position.

A check on P requires a probability distribution on assembled histories
meeting capacity **simultaneously** at every gap in P with probability
one. Across checks each column must keep the same distribution of its
complete history. Correlations across columns may vary. Include every
singleton check and any family of additional sets P. Put

~~~text
A = {56,57}      a = 1 if some P contains A, otherwise 0
B = {216,217}    b = 1 if some P contains B, otherwise 0.
~~~

**The minimum expected bill on roster 29 is 1949 + (a+b)/2.**
The same formula holds when each check must also preserve the joint
distribution within each block of either partition given below, or
within both partitions at once.

The [pair result](../PROOF.md) follows by taking two-element P. Even
the family of all sets containing neither A nor B, with four maximal
sets of size 318, leaves the value at 1949. In contrast, one common law
across all singleton checks would be supported on histories satisfying
every capacity. Its minimum is 1950 by the matching bounds below.

## Why the pair witness needs changing

Apply the [two lists of toggles](../witnesses.json) to the respective
histories of the ordinary mixture on roster 29. Call the resulting
histories X and Y. The original pair proof uses Y′ = Y − {474} + {460}.
X and Y′ have bills 1939 and 1959 and equal weight. The resulting
column marginals pass each pair inside {56,58,216}. They fail the triple.

To see this, use u,v,w,d,f,g for indicators of choosing X in columns
12,66,70,119,165,221. Each mean is ½. Column 152 also varies but
contributes the same loads here. [Direct enumeration](audit.py) gives

~~~text
L56  = 61 + u + 2v + 2f + g
L58  = 61 + u + d + 2f + g
L216 = 62 + 2v + w + d.
~~~

The first and last means are 64. Feasibility forces equality almost
surely, so u+g = v+f = 1 and w = d = 1−v = f. The middle limit then
gives 3f ≤ 2. This forces f = 0, contradicting its mean. The complete
membership check finds exactly A, B and this triple as inclusion-minimal
failures. This issue arises only when extending the original pair proof.

## Eight upper certificates

Keep probability ½ per history in the following three cases.

| a | b | Left history | Right history | Bills before swapping |
|---:|---:|---|---|---|
| 0 | 0 | X − {1848} | Y′ + {1834} | 1940 and 1958 |
| 1 | 0 | X − {474} | Y′ | 1940 and 1959 |
| 0 | 1 | X − {1848} | Y′ | 1940 and 1959 |

The first row makes one more exchange. Stay 1848 spans [214,219),
and 1834 spans [213,218). Both cover exactly 216 and 217 among the paid
gaps. [The restricted search](discovery.py) tests single deletions and
additions each with zero individual priced increment and identical sets
of paid positions. Ten of 17 exchanges retain the total bill and expected
limits. Only the displayed exchange passes all four required maximal
checks. This uniqueness is confined to that search. The
[receipt](report.json) retains every attempt under roster29.search.

Each maximal support omits one gap from each pair whose flag is zero.
Starting from the histories in the table, swap **every stay** in the
listed columns between them. Direct billing and load reconstruction
give the following results. In each row the two histories fit at every
included gap and have loads 63 and 65 in some order at each omission.

| a | b | Omitted gaps | Columns swapped | Bills after swapping |
|---:|---:|---|---|---|
| 0 | 0 | 56, 216 | 119, 165 | 1948, 1950 |
| 0 | 0 | 56, 217 | 70, 119, 165 | 1949, 1949 |
| 0 | 0 | 57, 216 | 66, 70, 119, 152, 221 | 1949, 1949 |
| 0 | 0 | 57, 217 | 66, 119, 152, 221 | 1948, 1950 |
| 1 | 0 | 216 | 119, 165 | 1949, 1950 |
| 1 | 0 | 217 | 70, 119, 165 | 1950, 1949 |
| 0 | 1 | 56 | 119, 165 | 1949, 1950 |
| 0 | 1 | 57 | 66, 119, 152, 221 | 1949, 1950 |

Each check P is contained in a maximal support for its family. Use the
law corresponding to such a support. For a = b = 1 instead take the
archived feasible schedule costing 1950, with probability one.

### Two partitions, one construction

In a given case first swap columns 119 and 165 to define the common
orientation. From that orientation the remaining switches exchange
all columns of E, F, both or neither, where

~~~text
E = {66,152,165,221}       G = {12,119}       F = {70}.
~~~

Let R be the other 221 columns. They have identical histories on both
sides. The same laws preserve the complete block distributions for both
of these partitions and all their refinements.

| Blocks | Sizes |
|---|---|
| E ∪ R, G, F | 225, 2, 1 |
| G ∪ R, E, F | 223, 4, 1 |

The two sizes reflect where the fixed columns go. The common orientation
matters because swapping only part of a block can change its law, even
when each column retains its law and the mean bill stays fixed.
[The verifier](strong.py) compares whole projected history multisets
at each row. [Controls](controls.py) also swap column 66 alone and
transfer just stay 481. The latter preserves each stay mean while
changing a complete column law.

### Which correlations are forced to change?

Fix the new 1949 column marginals. Exactly seven columns vary. In order
12,66,70,119,152,165,221 use bit 0 for the left history before swapping
and 1 for the right, with column 12 the most significant bit. All nine
paid gaps have expected load 64. A law meeting a support must saturate
each included paid gap almost surely. [Enumerating all 128 assignments](partition.py)
with those equalities and the other included capacities leaves

| Omitted gaps | Possible assignments before enforcing marginal probabilities |
|---|---|
| 56,216 | 10, 42, 85, 117 |
| 56,217 | 26, 101 |
| 57,216 | 27, 61, 66 |
| 57,217 | 45, 82 |

The last three rows each have one complementary pair summing to 127.
Each pair has midpoint at the required cube center. In the third row
the extra vertex lies off the line through that pair, so it gets zero
weight. Thus each of these three laws must give its two endpoints
weight ½ each.

Compare corresponding bits of 26, 61 and 45. Two columns have the
same bivariate law across these checks precisely when their XOR stays
constant. This gives exactly the classes E, F and G. Every one of the
14 cross-class pairs switches between equal and opposite choices.
Within-class joint laws are attainable across all four checks by the
construction above. Thus a largest block has 225 columns **for these
marginals and these four checks**. This does not constrain other
minimizing marginal vectors.

More generally, any solution at 1949 satisfying all four checks with
at most two supported histories per block needs at least three varying
blocks. The union of any two distinct maximal supports contains A or
B. A common coupling for either two would force cost at least 1949.5 by
the lower bounds below. Hence the four sets of feasible couplings are
disjoint. Each is a nonempty face of the fixed-marginal transportation
polytope since it just sets forbidden assignment masses to zero. With
at most two varying binary blocks this polytope is a point or segment
and has at most two disjoint nonempty faces. The construction attains
three varying blocks. Larger alphabets fall outside this argument.

## Matching lower certificates

In eighths of a unit the ordinary objective is

~~~text
8 O = 8 C + sum_t z_t (L_t − 64).
~~~

The positive z values on gaps 56,57,71,94,99,216,217,231,259 are
4,4,4,4,8,4,4,4,8 respectively. For each covered special pair P
remove both endpoint prices and add 8(F_P − 64). Group eligible stays
by destination batch and column. Tag the group whose smallest source
is 504 for A or 1878 for B. Let n_j count the positions of P spanned by
stay j, x_j indicate selecting it, and b_g indicate the tagged group.

~~~text
F_P = sum_g floor((b_g + sum_{j in g} n_j x_j)/2).
~~~

Then 2F_P ≤ 1 + sum_{t in P} L_t. Thus F_P ≤ 64 in a law fitting P.
Each summand belongs to one column, so its expectation is determined by
the shared marginals. A law fitting any superset suffices. Each expected
charge is nonpositive, even when different checks use different laws.

[The independent minimization](bounds.py) uses a network cut. In
eighths, serving two demands in a column costs 24−8x−8y−8xy for
incoming hit bits x,y. A missing predecessor gives a zero bit. Serving
one demand costs 16−16x. Each selected stay pays eight for a write if
its source missed and eight for validation if it crosses the update.
All quadratic coefficients after adding the floor charges are
nonpositive. Represent −qxy by a directed arc from x to y of capacity
q and subtract q from the unary coefficient of x. A selected variable
lies on the source side. Positive unary terms use sink arcs. Negative
terms use source arcs with a constant offset. The verifier checks
flow conservation, equality of flow and cut values, and the priced
bill by direct replay of the chosen stays and original floor functions.

| a | b | Minimum numerator | Divide by eight |
|---:|---:|---:|---:|
| 0 | 0 | 15592 | 1949 |
| 1 | 0 | 15596 | 1949.5 |
| 0 | 1 | 15596 | 1949.5 |
| 1 | 1 | 15600 | 1950 |

These values match the feasible means. For the other rosters the
individual-gap rows use the same grouping and allow several tags.
The right side for a general row is floor((64 |P| + number of tags)/2)
by the same rounding argument. The verifier checks the remaining
ordinary prices and the row weights are nonnegative.

## Exact cost of agreeing on a parity probability

Let μₜ be the law used by singleton t. For each special pair choose
one endpoint u and call the other v. Compare the probability that
**Lᵤ is odd** in μᵤ and μᵥ. The load examined is the same in both
laws. Limit the absolute difference to ε in [0,1], using a separate
tolerance for each pair. Use ε = 1 to impose no restriction. Define τ
for each pair to be zero if a check contains that pair, and otherwise
its ε.

**The minimum is exactly 1950 − (τ_A+τ_B)/2.** It stays the same if
the tolerance must hold across every check and for both endpoint
loads of that pair. If the endpoints have different tolerances, take
the tighter one. Both earlier block partitions may still be required
at once.

For the lower bound put X = Lᵤ−64, and let I(X) be the indicator
that X is odd. Its value is at most −X when X ≤ 0. Under μᵥ,

~~~text
2(F−64) ≤ 2 floor((1+X)/2) = X + I(X).
~~~

Taking expectations and using the common mean of X gives

~~~text
2 E[F−64] ≤ E under μᵥ of I(X) − E under μᵤ of I(X) = Δ.
~~~

The left side is fixed by the column marginals. Thus it is at most ε,
and also at most zero if the pair is covered. Apply the two-row
certificate of 1950 and subtract the two possible excesses.

For the upper bound, independently set each pair's flag to one with
probability 1−τ. Use these same four mixture weights for every check.
A covered pair is always flagged. Given the flags, select a row of the
upper table whose support contains the check, using the deterministic
schedule if both flags are one. When a flag is one, the odd probability
of either endpoint is constant across the rows for those flags. When
it is zero, each endpoint has load 64 if included and 63 or 65 if
omitted. The range of each odd probability across all laws is therefore
at most τ. Conditional block marginals are common across checks, so the
mixture preserves them. Averaging the four costs gives the claimed
minimum. In particular, enforcing agreement on the parity probability
at just gap 56 between μ56 and μ57 alone buys the full half-unit gain
of A when no pair is covered.

There is a further consequence for an aggregate constraint. With
one endpoint chosen per pair, require only Δ_A+Δ_B ≤ λ for λ ≥ 0.
Even cancellation of signed differences is allowed. The minimum is

~~~text
max(1949 + (a+b)/2, 1950 − λ/2).
~~~

The two lower bounds follow from the original support theorem and the
signed inequalities above. Choose zero tolerances on covered pairs
and split min(λ,2−a−b) over the remaining ones, at most one per pair.
The same mixture reaches the bound.

[The parity verifier](parity.py) checks the integer inequalities on
29,705 input pairs, computes the nine probability profiles and replays
64 rational mixtures plus 84 aggregate budgets across the four
possible coverage cases. The
algebra covers continuous tolerances. What is shared is a probability
of a binary event involving the total load, potentially a high-order
correlation. This says nothing about the number of bits needed to
represent or evaluate that probability.

## Sharing a load moment

The [moment calculation](MOMENTS.md) adds a consistency constraint to
the model. Forcing one second moment to agree across two singleton
checks, even to tolerance just below one, already changes the rounded
certificate. That result uses information beyond a shared distribution
per column.
