# Price denominators beyond two gaps

Consider m ordered priced gaps. Each stay occupies an interval. A group
contains at most two stays ending together. Write h_g(S) for the sum
of the nonnegative gap prices on the local occupancy of selected
subset S and f_g for any integer table. Use precisely the inequalities

~~~
sum_g f_g(S_g) <= floor(K sum_j q_j + sum_g theta_g)
theta_g = max_S ( f_g(S) - h_g(S) ).
~~~

Summing the local upper bounds, pricing at capacity and using integrality
gives the displayed row on every feasible assignment. The groups
partition the stays. There is no restriction on the integer table values.

Expected loads of the point being separated must obey integer capacity
K. The objective here is maximum violation on the supplied marginals,
including the question of whether it is positive. This is distinct from
optimizing the tariff bill.

## Sharp bound in the abstract interval model

A common price denominator **at most 2^m** always suffices. A family of
abstract interval instances needs exactly that bound even to find one
positive violation. The upper bound and sharp example still apply
under a sum limit of one. The common denominator can be smaller without
dividing 2^m. For m=3 a separate example requires thirds and defeats
the uniform eighth grid. The examples satisfy every separately projected
hull on m-1 gaps. The precise relation to contiguous physical rosters is
given below.

### Upper bound

Subtract integer parts of the prices and the corresponding integer
load terms from the tables. This preserves offsets and cannot reduce
violation because expected loads obey the capacities. Restrict to the
unit cube. If present, the simplex boundary P_m=1 below has another
ordinary incidence normal. With fixed tables the pre-floor bound is
affine on each cell of the price arrangement and has a minimum at a vertex. Taking
the floor preserves this choice.

Use prefix coordinates P_i = q_1 + ... + q_i and P_0 = 0. This is an
integer change of coordinates with integer inverse. A stay spanning
priced gaps a+1 to e has price P_e-P_a. Ties between two subsets of
a group have integer right sides. Ignoring an overall sign, the possible
nonzero left sides, including cube boundaries, are

~~~
P_e - P_a
2 P_e - P_a - P_b       with a,b < e.
~~~

For the second form a=b is allowed. The difference of two nested
intervals is itself an interval. More generally each normal is a sum
of at most two signed incidence rows. Any square matrix of incidence
rows with the zero-coordinate column deleted has determinant 0, 1
or -1. Expand a row with at most one nonzero entry, or observe zero
row sums if every row has two entries. Multilinearity thus bounds the
absolute determinant of m independent normals by 2^m. Integer right
sides give a common denominator dividing that determinant. This proves
the claimed upper bound. With up to s stays per group the same signed
incidence expansion gives the upper bound s^m without a sharpness claim.

For three gaps the absolute nonzero determinants are 1,2,3,4,6,8.
Consequently the union of grids with denominators 6 and 8 covers all
vertices. Neither the 8-grid alone nor the 6-grid alone is sufficient.

### Two gaps and the residue recurrence

For two ordered gaps the possible price lines in the open unit square
are x=1/2, y=1/2, x+y in {1/2,1,3/2}, and x+2y in {1,2}. Intersecting
the lines with each other and the boundary gives eleven vertices.
Reduce unit coordinates by integer subtraction and drop zero, which
cannot separate. In quarter units the remaining ordered list is

~~~
(2,0), (0,2), (2,2), (2,1), (2,3).
~~~

The first four suffice when the sum is at most one. With price
numerators a,b and denominator d, use W=d h on a group. Replacing its
table by floor(h+theta) dominates that table pointwise and preserves
theta by equality at a maximizing subset. Subtract an integer constant
from the whole table, which preserves violation. The resulting table
has entries floor((W+t)/d) with 0 <= t < d and t equal to -W(S) modulo
d for some maximizing S. This retains the integer part of every price,
including that of a stay crossing both gaps.

Start the numerator at K(a+b) and add one shift per group. For each
residue modulo d keep the best expected table sum less the accumulated
integer quotient. An added shift earns its group's expected table
value and pays one per carry. Equal-residue prefixes have the same
future carry pattern. This proves exactness. [model.py](model.py)
scales by the common probability denominator. It exposes both the
signed maximum and its positive part. At d=4 there are at most four
states and four shifts.
A fixed pair therefore takes linear arithmetic work in the number of
groups. No similar constant follows for arbitrarily many priced gaps.

### The general lower bound

For one gap at K=1 take one pair selected fully with probability one
half and otherwise empty. Half price bounds the full-pair indicator by
zero, while integer prices never separate a point obeying mean capacity.

Let d=2^m with m >= 2, r=d-1 and K=r times 2^(m-1).
For each i=1,...,m create n_i = r times 2^(i-1) groups. Each has two
stays ending just after gap i. One spans gaps 1 through i and the other
only gap i. In its local distribution the full pair and the empty set
each have probability one half. The full load vector v_i has ones in
positions before i, a two at i and zeros later. Hence expected load
in gap j is n_j plus half the sum of n_i over i>j, exactly K.

Every choice of m-1 capacities admits an exact coupling of these
marginals. If gap h is omitted, take two equiprobable assignments
selecting complementary groups. For type i use counts (n_i +/- y_i)/2
where y_i is -2^(i-1) for i < h, 2^(h-1) for i=h and zero for i > h.
These are integers between zero and n_i. For j other than h the
imbalance 2 y_j + sum_{i>j} y_i vanishes, giving load K on each
retained gap in both assignments.

Set q_i=2^(-i). Every full pair costs one. The row counting all full
pairs has offset zero. Its expected value is r(d-1)/2, a half-integer,
equal to the pre-floor bound K sum q_i. Violation is one half.

Now suppose a common denominator b<d could separate. Normalize each
empty entry to zero. For any table its per-group expected shortfall

~~~
E[h_g] + theta_g - E[f_g]
~~~

is nonnegative. If the full price is nonintegral, that shortfall is
at least half its distance to the nearest integer. Indeed for a full
entry z the offset is at least max(0,z-h_g(full)). All n_i groups
of any such type contribute a total shortfall at least
n_i/(2b) >= 1/2. Flooring gains strictly less than one. A positive
violation, being a multiple of one half, would require shortfall
strictly below one half.

Otherwise every v_i dot q = 2P_i-P_(i-1) is integral. By induction
the least common denominator divides 2^m. Being smaller, it divides 2^(m-1),
so K sum q_i is integral. Replace unsupported partial entries by zero.
The remaining offsets are integral because both supported prices are
integral. This can only improve violation, yet flooring gives no gain.
This excludes every smaller denominator.

Within the same odd-multiplicity construction the chosen r is tight.
For any smaller positive odd r use denominator d-1, reduce the first
target numerator by one and keep all others unchanged. Only the first
type has a nonintegral full price, smaller than one by 1/(d-1). Counting
all full pairs incurs total shortfall r/(2(d-1)) < 1/2, so it still
separates. The checker exercises the next smaller odd multiplicity.

For m=3 the sharp instance has K=28 with 7,14,28 groups. It also
extends to K=64 by adding 36 deterministic singletons active on every
gap. At the target prices count each singleton with offset 1/8.
The two sides rise by the same integer. Conversely dropping deterministic
groups and subtracting their occupied capacity can only improve any
violation, since each local offset covers its reward minus its price.
Thus the denominator obstruction survives. The general construction
uses (2^m-1)^2 groups before padding. Its sharpness in m does not give
an exponential lower bound in the total input size.

### A non-dyadic obstruction

Use these four types at K=32. All groups are empty or full.

| Full load vector | Copies | Full probability |
|---|---:|---:|
| (1,2,0) | 16 | 1/3 |
| (0,1,2) | 16 | 2/3 |
| (1,1,1) | 16 | 2/3 |
| (1,0,0) | 16 | 1 |

The last two types are singletons. All expected loads equal 32.
Three equiprobable assignments suffice for each proper hull. Choose
the following counts (x,y,z) in the first three types. Always take
all 16 deterministic groups. For each type allocate successive counts
to consecutive group labels cyclically. This gives every individual
group its exact frequency.

| Omitted gap | x in the three assignments | y | z |
|---|---|---|---|
| 1 | 5,5,6 | 2x | 32-4x |
| 2 | 4,6,6 | (16+x)/2 | 16-x |
| 3 | 5,5,6 | 16-x | 16-x |

At prices (1/3,1/3,1/3) count every selected full group. Their expected
total is 128/3 and the bound is 42. Offsets vanish except for 2/3 per
deterministic group. On the eighth grid a nonintegral full price on
any of the first three types incurs shortfall at least
16 times (1/3) times (1/8) = 2/3. The violation would be strictly below
one third, hence cannot be positive. If all three prices of these full
vectors are integral, their determinant of three forces a denominator
dividing three. On the eighth grid this means integral prices, again
giving no violation. The same argument applies to any common denominator
at most eight coprime to three.

### What transfers to physical streams

For a separate two-gap example use the [65-row convention](PROOF.md).
Emit DEGRRYRPUVXPYYXUV with lengths 260,129,325,130,261 and K=3.
Let P be both stays from batch 2 to 3. X,Y are the terminal pairs into
batch 4 with Xa and Yb spanning both critical gaps after batches 2 and
3. The bare word names below denote stays beginning at 2.

~~~
Primary, equally likely       Alternative, equally likely
P + Xa                        P + X + Yb
P + Yb                        P + Y + Xa
X + Y + Ua                    X + Ua
X + Y + Va                    Y + Va
~~~

No other stays are selected. To raise capacity add a matching number
of fresh columns before and after the sequence, at most seven complete
events per extra batch, and always keep their a stays. The two lists
agree on every column distribution. Only the late critical gap may
overflow in the first list, only the early one in the second. Thus only
one pair needs a price search. Applying the recurrence to every numerator
pair on the grids of denominators 1,2,3,4 gives maximum violations
0,0,0,1/2 at K=3,4,64. This establishes physical two-gap sharpness
for separation at those points. The [connected bill example](PROOF.md)
admits equal two-thirds prices for its decisive row.

For m >= 3 even a contiguous stream admits an arrangement vertex at the
dyadic vector above. Start with one complete event per batch for m
distinct columns. Then repeat each column i in the next m batches.
The first such batch contains column 1 and the first 64 rows of column 2.
Each middle batch i begins with the last row of column i, repeats its
entire event, and ends with the first 64 rows of column i+1. The final
batch begins with the last row of column m then repeats its whole event.
Coalescing inside batches leaves one incoming pair of each type v_i
on the m gaps preceding these final batches. Their full-pair tables
have simultaneous tight ties 2P_i-P_(i-1)=1, giving the vertex.
This establishes attainable **price geometry**. Whether these physical
rosters admit points requiring denominators above four remains open.

There is a direct obstacle to copying the abstract lower-bound family
verbatim. For type i>=3 the long word must cross the first priced gap
and the short word must start after gap i-1. If the short word were b,
the preceding a row of that event would refresh the long word after
gap 1. If the short word is a, the b row of that same event must wait
until after gap i or it would refresh the long word too early. The
event must therefore cross the physical boundary at gap i. Only one
event can straddle that boundary. The abstract construction needs many
such groups. Neither abstract point is asserted to be a realizable
contiguous roster or to give any physical bill gap.

### Finite checks

[denominators.py](denominators.py) computes exact rounded bounds for every price vector on
the requested small grids. For its empty/full distributions, after
normalizing empty entries, unsupported partial entries can be zero.
Floor or ceiling of the full price suffices. Raising the full coefficient
beyond the ceiling adds one to the offset per unit and at most one to
expected reward. The checker enumerates the number rounded up within
each identical type and keeps the best scaled score per residue.
The m=3 checks cover every denominator from one to eight. Larger m
use count identities and selected target tests rather than exhaustive
price search. The same script builds the physical tie rosters and
checks the separate two-gap points.
