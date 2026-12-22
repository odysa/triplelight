# A single scan of a slot permutation verifies two strict axis orders

The [mixed image](mixed.md) keeps one permutation P from label-major
posting slots to subject-major local slots. R denotes the number of
point cells, x the subject and y the PO label. In both orders the
secondary key increases. Two directories mark the live coordinates
and the nonempty groups. This section applies to the residual alone.
A disjointness test against any retained paths is still necessary.

```text
Before  checked P → direct posting projection → check rows strictly
                  → sampled inverse projection → check labels strictly
After   checked P → adjacent postings + seen local slots → both orders
         either procedure → validate projected support and exclude paths
```

## Characterization

Assume R>0, a permutation of [0,R), and two sets of group starts A,B
in local and posting order respectively. Both include slot 0. A slot's
coordinate is the live ID of the group containing it. Live ID sequences
are strictly increasing. Write inv for the inverse permutation. Then
these conditions are necessary and sufficient for both projected
streams to be strictly ordered within every group.

1. If inv(i−1)>inv(i), require i in A.
2. If P(j−1)>P(j), require j in B.
3. If P(j−1)+1=P(j)=i, require i in A or j in B.

The first two are the familiar descent conditions for nondecreasing
projections. See [Petersen on contingency tables](https://dmtcs.episciences.org/articles/6353/download#page=10)
and [Cerbai and Claesson on binary Burge matrices and compatible orders](https://akc.is/papers/043-Caylerian-polynomials.pdf#page=26).
Here the storage uses the *same* increasing tie direction on each
axis. The third condition checks the binary restriction explicitly.

**Proof.** Under strict orders, every adjacent pair within a local
group must have increasing posting slots. Every adjacent pair within
a posting group must have increasing local slots. A unit rise without
either boundary gives two copies of the same cell. Hence all three
conditions are necessary. Conversely the first two give strictly
increasing opposite slots within groups. Consider two consecutive
posting slots j−1,j in one group whose local slots belong to a common
row. Their local slots increase. If another local slot lay between,
it too would belong to that row, requiring a posting slot strictly
between j−1 and j. Therefore the local slots differ by one, excluded
by condition 3. Thus all rows within the posting group are distinct.
Every cell is unique, so the row projections are also strict. ∎

For fixed P put a=desc(inv), b=desc(P) and let c count unit rises.
Every unit rise uses two boundary variables that are neither forced
by descents nor shared by a different unit rise. The generating
polynomial counting legal starts by row and label groups is

    X^(1+a) Y^(1+b) (1+X)^(R−1−a−c) (1+Y)^(R−1−b−c) (X+Y+XY)^c.

Each mandatory cut is present, every independent cut may be present
or absent, and each linked pair has the three displayed possibilities.
Consequently the count with unrestricted dimensions is
2^(2R−2−a−b−2c) 3^c. These counts use dense ranks of occupied groups,
exclude the term assignment and ignore possible collisions with paths.
The current image still stores its explicit bitmaps. The information
bound does not claim realized byte savings.

## Direct check

When reading i=P(j), inv(i−1)>j iff the predecessor of i has not
appeared. The [verifier](../../stair/points/order.rs) keeps a seen
bitset, the previous local slot and three counts. It also checks
permutation integrity even when that was independently certified.
It reads one entry of P and at most two start flags per slot.
The order check needs O(R) operations and 8 ceil(R/64) bytes plus
constant state. The [tests](../../stair/points/order.rs) enumerate
769,641 triples of permutations and boundary assignments for
1≤R≤6. Projection comparisons independent of descents accept exactly
27,217. The polynomial's value at X=Y=1 agrees for each permutation.

The independent live-rank check and path collision barriers remain.
To exclude residuals from the next vertical segment starting at x,
find the first local slot belonging to a row ≥x. Pop posting slots
of this column in decreasing order while P(j) reaches that cut.
Only the smallest popped local slot needs decoding to a row. This is
exactly the least competing row found by the prior barrier. Empty
path streams need no barrier table. The proof charges the single
permutation pass only to the pure order test. Header checks, cycle
reconstruction, collision tests and identity of physical images are
separate costs.

## Space obstruction even with a promised permutation

The pure order test has worst-case Θ(R) bits for an exact one-pass
stream. Suppose an algorithm can read P once from left to right,
has free read-only access to the two fixed boundary sets, and has
no inverse, sample hints, rewind, external store or auxiliary
permutation-dependent state. Set R=2m, one row per adjacent pair
of local slots, and a separate label for every posting. For arbitrary
subsets U,V of [0,m) stream the following four blocks in order.
Within each block use increasing indices.

1. Send the even slots 2i for i in U.
2. Send the odd slots 2i+1 for i in V.
3. Send the even slots 2i for i outside U.
4. Send the odd slots 2i+1 for i outside V.

Every input is a permutation. Rows are ordered iff every odd slot's
even predecessor has already appeared, precisely V⊆U. Tests cover
all 87,380 choices with 1≤m≤8.

Restrict both subsets to size floor(m/2). The three state messages
after blocks 1,2,3 must distinguish all diagonal pairs (U,U).
If (U,U) and (V,V) produce the same messages, crossing them preserves
every message by induction and accepts (U,V) incorrectly. All block
lengths here are fixed. Thus s state bits require
3s ≥ log₂ binom(m,floor(m/2)) ≥ m−log₂(m+1).
For a fixed p positive number of full forward passes there are
4p−1 messages including handoffs between passes. The same argument
gives the corresponding bound. With random bounded error and arbitrary
subsets the four blocks reduce disjointness of the complement of U
and V to this test. Counts at block boundaries add only O(log m)
communication per message. The [standard communication lower bound](https://people.cs.uchicago.edu/~razborov/files/dis.pdf#page=1)
again gives linear bits for any fixed p. The actual reopened image
allows random access and sampled inverses. The lower bound only
compares the restricted sequential checks.

## Registered supplemental comparison

The [slot audit](slots.py) runs all eleven training inputs from
the [mixed panel](../../results/staircase/mixed.md) on the same
single low-priority worker, subject to its disk and RSS guards. Test
five strategies in fixed order. The all-point control pays for all
R=N slots, the same term catalog and an empty Sweep (339 bytes
including the 16-byte frame). Then repeat prices 2,4,8,16 with
unchanged matching, bitmaps, queries and event navigation. These
55 calls each open the same bytes twice serially, first projecting
both orders as before, then using the direct validator. Measure
each opening separately. Require byte-for-byte reserialization
after direct validation, agreement on the 90 probes, and all six
complete orders. Verify all numerical counters from the previous
44 mixed calls, including their original check and byte inventory.
Keep all failures and omissions. No elapsed time comparisons.

For whole repetitions q≥1 of the same 90-operation packet, compare
nominal packed bytes O+qP with O' + qP'. Here O is the requested
validation charge and P the packet charge. The strict advantage
when P<P' starts at max(1,1+floor((O−O')/(P'−P))). For P>P' it
holds only through floor((O'−O−1)/(P−P')). At equal per-packet cost
it holds exactly when O<O'. Report both validators relative to
guarded F and the direct validator relative to all points under
the same direct validation. These inequalities are exact per
charged read. Repetitions do not model cache warming or user time.
The comparison is supplemental and uses the same training data.
Use the [same compiler command](mixed.md) and run

```sh
digest=$(shasum -a 256 "$worker" | cut -d' ' -f1)
nice -n19 python3 -B study/fixtures/slots.py "$ledger" \
    --exe "$worker" --sources "$root" --sha256 "$digest"
python3 -B study/fixtures/slots.py "$ledger" --sha256 "$digest"
```
