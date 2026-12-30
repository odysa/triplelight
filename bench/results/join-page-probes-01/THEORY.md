# Ordered pages as rank queries

## Access contract

The outer relation is ordered by predicate, subject, object (PSO). Within
each matching object the inner relation is ordered by predicate, object,
subject (POS). A request gives a zero-based start and a length L, and asks
for all ordered triples of bindings (outer subject, object, inner subject).
Only full pages, 1≤L≤n, are considered. This fixes a physical traversal
order and retains all matches, including diagonal matches in a self-join.

The reader knows the construction, fixed dictionary, subject runs,
posting lengths, coarse inverse fields floor(slot / block width), and
the fixed inner relation for the two-predicate case. One index supports
all starts for the chosen profile and length. At most 2^s advice strings
can be chosen after seeing the input. All data-dependent layout choices,
directories and retained state beyond public information count toward s.
The lower bound gives the reader the advice and all computation for free.
Each query starts without information learned in previous queries.

A scalar base probe reads one actual outer slot or one exact inverse
posting coordinate. A rank, seek or count restricted to a fixed key is
also allowed when it can be simulated from at most one input bit. The
exact inverse is granted even if an implementation stores only coarse
fields. A grouped probe may adaptively inspect at most b signal bits.
A packed word or cross-key seek must be charged by the number of signals
needed to simulate it. A function of unboundedly many signals lies outside
this model unless stored in the advice. Grouped upper bounds assume that
any consecutive run of up to b signals can be read in one operation.
Fixed alignment constraints can add boundary costs.

## RDF realization

Choose n independent bits x₁,…,xₙ. Define yᵢ=xᵢ, yₙ₊ᵢ=1−xᵢ,
Sⱼ=Σ_{i≤j} xᵢ and Rₐ=Σ_{i≤a} yᵢ, with empty sums zero. Thus

    Rⱼ = Sⱼ,       Rₙ₊ⱼ = Sₙ + j − Sⱼ,       R₂ₙ = n.

There are private object labels gᵢ,hᵢ and one common label z. Each
pair a=1,…,2n uses i=1+((a−1) mod n) and two new singleton subjects,
in increasing order. PSO slot 2a−2 has gᵢ if yₐ=1 and hᵢ otherwise.
Slot 2a−1 has z. Every label and subject can be represented by an IRI.

Each gᵢ and hᵢ occurs once, z occurs 2n times, and the z posting is
public. All projected coordinates are zero in one 4n-slot coarse block.
The gᵢ position divided by 2n and rounded down is 1−xᵢ. A position
or posting probe reveals at most one signal. No assumption of freely
permuting tied subject rows is needed.

Set M=4n. Profile B's inner predicate gives z the M distinct ordered
subjects v₀ through v_{M−1}, each gᵢ one fixed subject and each hᵢ
none. The query returns T=2nM+n bindings. Profile C uses another inner
predicate with one fixed distinct subject for each gᵢ,hᵢ and none for z.
It returns 2n bindings. With both predicates present the graph contains
4n+(M+n)+2n=11n source triples.

### Reading a sum from a returned term

Marker a begins at (a−1)M+Rₐ. For each integer e in [n,M−L] the entire
page at (a−1)M+e comes from that marker. Its first inner subject
v_{e−Rₐ} reveals Rₐ. There are A=M−L−n+1 such starts per pair,
covering at least half of all T−L+1 full-page starts. The owner is known.
Projecting away the inner subject can remove the information.

If c predetermined signals alone are disclosed, marker n needs all n−c
remaining scalar probes on every input. Flipping any unprobed signal
changes its returned term and preserves the transcript. Reading the
remaining signals suffices for all pages. Over the marker starts the
exact mean is (n−c)/2 because signal i affects n−i+1 first-half and
i−1 second-half prefixes. The position choice must be fixed. A free
data-dependent position could encode Sₙ by choosing index Sₙ+1 for
interior sums and index one for either extreme, whose bit distinguishes
the two extremes.

## Arbitrary advice and the rank bound

The systematic bit-vector rank tradeoff is established prior work.
See [Golynski's paper](https://www.sciencedirect.com/science/article/pii/S0304397507005312)
and [thesis](https://cs.uwaterloo.ca/~imunro/Golynski.pdf).
Here is a direct counting argument that also gives constants for the
page-start distribution.

Let c(q)=log₂(2^q / binom(q,⌊q/2⌋)), with c(0)=0. Suppose a fixed batch
of requests determines the sums of k disjoint intervals of q signals.
Let D be the total charged probes when those requests are run separately.
For uniform independent signals,

    s ≥ c(q) [ k − b E(D)/q ].                                  (1)

For each advice string simulate the batch as one binary decision tree
on coordinates, reusing bits already exposed in the simulation. At a
leaf let p≤bD be the number of exposed coordinates and uⱼ the hidden
count in interval j. The answers prescribe the remaining sum in each
interval. At most 2^(n−p−Σ c(uⱼ)) inputs with this advice reach the leaf.
Valid leaf transcripts for fixed advice are prefix-free, so their
2^(−p) sum is at most one. Multiplying the leaf counts by 2^(Σ c(uⱼ))
and summing gives E[2^(Σ c(uⱼ))]≤2^s. Convexity yields s≥E[Σ c(uⱼ)].
Finally Σuⱼ≥kq−bD and c(u)≥(u/q)c(q) for 0≤u≤q.

For the last inequality c(u)/u is nonincreasing. The odd and following
even c values agree. For the even-to-odd step at 2a it suffices that

    2a ln(1+1/(2a+1)) ≤ ln(2^(2a)/binom(2a,a)).

For a=1,2 this follows from (4/3)²≤2 and (6/5)⁴≤8/3. For a≥3 the left
side is below one and the right is at least ln(16/5)>1. Also
c(q)≥½log₂(q+1). At 2a the central probability is the product of
(2i−1)/(2i) for 1≤i≤a. Each squared factor is at most (2i−1)/(2i+1),
so the bound telescopes. The neighboring odd probability is identical.

### All starts

Let t be an integer probe cap and d=bt. Query first-half markers
q,2q,…,⌊n/q⌋q. Differences of the terms' ordinal values recover the
block sums. Equation (1) gives

    s ≥ ⌊n/q⌋ c(q) (1−d/q).                                      (2)

For 1≤d≤n/2 choose q=2d. The result is at least
⌊n/(2d)⌋ log₂(2d+1)/4 bits. Concatenating independent copies with
disjoint object and subject namespaces multiplies this lower bound by
the number of copies, even under joint advice. Zero probes require n
bits per copy since the first-half terms reveal every signal.

For the uniform mean over inputs and all full-page starts, fix e in the
marker range and batch each half's requests by residue modulo q. Within
each batch, differences at distance q recover disjoint block sums. The
first half has n−q+1 differences in total including the one from R₀.
The second half supplies n−q without a half-boundary query. Complement
sums also determine signal sums. Pay the full s per batch, sum (1)
within each half and clip negative bounds to zero. With [v]₊=max(0,v),

    mean probes ≥ A q / (b(T−L+1)) ×
        ( [n−q+1−qs/c(q)]₊ + [n−q−qs/c(q)]₊ ).                  (3)

For a mean target t and integral 1≤d≤n/16, use q=4d and
A/(T−L+1)≥1/(4n) to obtain s≥n log₂(4d+1)/(32d).
The argument allows exact adaptive trees. Random tapes for a zero-error
algorithm can be fixed first and then averaged.

### Matching upper bounds

Partition x into groups of h consecutive signals, with a possibly shorter
last group. The k=⌈n/h⌉ group counts use k⌈log₂(h+1)⌉ bits. They
determine S at both group boundaries. At local position i in a group of
length q, recover the signal and preceding sum by reading from the nearer
end, including the signal. This takes min(i,q−i+1) scalar probes. The
second half follows from Sₙ. Hence h=2d suffices for at most t grouped
reads and gives the matching Θ(n log₂(1+d)/d) bound when 1≤d≤n/2.

To decode any full B page starting at r, put a=⌊r/M⌋+1 and e=r mod M.
If e+L>M, advance a and subtract M from e. Retrieve only (Rₐ₋₁,yₐ).
Use a terminal virtual pair 2n+1 with values (n,0). Each relative
position j from e to e+L−1 falls in one of three cases.

* j<Rₐ₋₁ selects the previous marker at ordinal M+j−Rₐ₋₁.
* j=Rₐ₋₁ and yₐ=1 selects the fixed match of gᵢ.
* Otherwise use marker a at ordinal j−Rₐ₋₁−yₐ.

Since 1−L≤j≤M−1 and L≤n, these are the only possibilities.
The virtual pair always uses the preceding marker. A page crossing
independent copies has a public suffix of the previous final marker.

For n/2≤d<n set u=n−d. Storing the first u and last u signal sums uses
at most 2⌈log₂(u+1)⌉ bits. To recover signal i and its inclusive prefix,
read 1,…,i if i≤u. Otherwise read u+1,…,i and add the first summary.
Reverse this rule for the inclusive suffix, which plus i−1 is the entering
prefix of second-half pair n+i. Each interval has length at most d.
The single-sum page needs at least c(u)≥½log₂(1+u) bits by the
[central bound](CERTIFICATES.md). Thus the optimal advice in this regime
is Θ(log₂(1+u)). At d≥n no advice is necessary.

## Positive-degree self-join

Keep the original outer rows and append gᵢ,z,z on three fresh singleton
subjects per index i. Use this one predicate for both edges. It has 7n
triples and degrees 2,1,4n for gᵢ,hᵢ,z, respectively. There are
T′=16n²+5n results. Grant the degrees and marker posting for free.
Private inner coordinates are now charged because disclosing the whole
inner relation would reveal the outer data.

**The enclosing width is 8n. Its half-block digit is constant.** Both
possible first positions are below 4n. At quarter-block resolution 2n,
the first gᵢ coordinate divided by 2n and rounded down equals 1−xᵢ.
The second gᵢ coordinate is fixed. The same signal can also be recovered
by probing an actual slot or exact coordinate.

Each primary pair has one baseline private match and yₐ additional
matches. The marker pages now start at (a−1)(M+1)+1+e and still reveal
Rₐ. Equation (2) is unchanged. Use T′ in (3), with A/(T′−L+1)≥1/(9n).
For example q=9d gives the same order for mean cost when 1≤d≤n/36.

Use nominal stride M+1 and private width 1+yₐ in the page decoder.
The first private subject is the outer one. The second, when present,
is fixed in the tail. After the primary 2n(M+1)+n rows, each tail group
contributes 2+2M. A length-L page can hit at most one tail private slot.
Its first inner subject costs at most one read. A page crossing into the
tail begins inside the last public marker. Thus the same upper bounds
hold for full bindings.

## Public addresses, unknown terms

In profile C the 2n outputs expose x followed by its complement.
Every address is public. For 0≤s≤n the exact worst-case cost in scalar
probes is L−⌊Ls/n⌋ for every 1≤L≤n. For just one prescribed page the
exact cost is max(0,L−s), by counting its L distinct bits and storing
as many of them as the budget allows.

For the shared-index result, let X be independent uniform bits, A the
advice, and hᵢ=H(Xᵢ | A,X₁,…,Xᵢ₋₁) in bits. The chain rule gives
Σhᵢ≥n−s and 0≤hᵢ≤1. A page using signal set I has conditional answer
entropy at least Σ_{i∈I}hᵢ by conditioning on all earlier signals.
This is at most expected scalar reads, since for fixed advice the binary
transcript is prefix-free and determines the answer. The first n starts
are cyclic length-L windows. Each signal appears L times. Summation
and integer rounding give the lower bound. Publish signal i exactly
when ⌊is/n⌋>⌊(i−1)s/n⌋. This schedule repeats on the complement,
reveals at least ⌊Ls/n⌋ positions in every page and attains the bound.

For any start distribution independent of X let pᵢ be the probability a
page uses signal i. The same argument minimizes Σpᵢhᵢ under the stated
constraints. The exact optimal mean is the sum of the n−s smallest pᵢ.
Store the s most frequently used signals. For uniform full starts,

    pᵢ = [L+min(i,n−i+1,L,n−L+1)]/(2n−L+1).
