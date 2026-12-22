# An exact fallback for multiple equal-code candidates

Only 245,128 of the 626,028,162 ordinary [byte filter](role-byte-guard.md)
calls admit two or more candidates. Can these calls also stop
after at most one full ID test? A static fusion node suffices.
Its descriptor space and arithmetic make the resulting tradeoff
different from the [singleton refinement](role-residue.md).

This is a use of known integer predecessor techniques.
[Fredman and Willard](https://khoury.northeastern.edu/home/pandey/courses/cs7800/spring26/papers/fusiontree.pdf)
distinguish keys by selected bit positions.
[Dinklage, Fischer and Herlez, p. 12](https://arxiv.org/pdf/2104.06740#page=12)
already discuss bit extraction and 16-way parallel search.
The [standalone reference](role_fusion.rs) uses portable bit
extraction and two broadword comparisons of eight lanes for a
rank test. The claim below concerns a complete predecessor
cut and its cost in this particular suspended lookup.

```text
two or more live candidates
  before   search the original live hull
  after    extract query sketch -> packed predecessor and successor
                              -> one full ID, even for an inactive rank
                              -> exact hit or a second packed rank test
```

## The cut

Let $a_0<\cdots<a_{n-1}$ be all present roster IDs, $1\le n\le16$.
Form $M$ from the highest differing bit of each adjacent pair.
Given $x$, compact its bits in $M$ into a contiguous integer
$z(x)$ with the same significance order. The mask has at most
15 bits. Whenever two roster keys differ first at bit $h$,
some adjacent pair between them switches at $h$. All keys
between those two share their prefix above $h$. Thus $h$ is
in $M$ and the sketches of the roster keys strictly increase.

Choose a sketch $z(a_i)$ sharing a longest high-bit prefix with
$z(x)$. It suffices to try the predecessor or equal sketch and
the successor, clipping at either end, and choose the smaller
XOR with $z(x)$ among them. Indeed sketches with a fixed prefix
occupy a consecutive interval containing the query sketch.
One neighbor of the query attains the best possible prefix
length. Extra lower bits can break a tie arbitrarily.

Read $a_i$ once. An equality settles the query at rank $i$ and
the next cut $i+1$. Otherwise take $h$ to be the highest bit
of $x\mathbin{\mathrm{xor}}a_i$. The sketches agreeing with
$z(a_i)$ above $h$ form a block. Compute its endpoints by
setting the lowest $t$ sketch bits to zero and one respectively,
where $t$ counts positions in $M$ at most $h$.

All keys in that block share the actual bits of $a_i$ above $h$.
A difference there would be visible by the adjacent-pair
argument. None can have the bit of $x$ at $h$. Otherwise $h$
itself would be in $M$ and this key would have a longer common
sketch prefix with $x$. Keys outside the block differ above
$h$ and their order against $x$ agrees with their order
against $a_i$. Therefore the block lies entirely on one side of
$x$. The cut is just before the block if $x<a_i$ and just after
it otherwise. Only the corresponding endpoint needs to be
ranked. There can be no equality.

The result gives exactly the number of all roster IDs at most
$x$. Test the returned equal rank against the live mask before
issuing credit. Advance to the maximum of the prior cut and the
returned cut. On a new list reset the cut as usual. Inactive
keys may participate in computing the boundary, but cannot
become new arrivals. The active suffix is unchanged even
across subsequent calls on different targets.


## Metered versus added work

The implementation uses a 64-bit mask and 16 unsigned 16-bit
lanes. Each sketch fits in 15 bits. Pad unused lanes with
32,767. For a test value $q$ broadcast $q+32768$ to all
lanes, subtract the packed sketches and count high bits.
There is no borrow across lanes. Clip the result at $n$ in
case padding counted as a valid maximum. The code stores
each half as bytes and explicitly converts from little endian,
so the two packed words require no 16-byte struct alignment.
It uses no CPU feature detection.

One additional node per axis costs 40 bytes at eight-byte
alignment. Two permanent nodes increase the request's two
descriptors from 64 to **144 bytes**, even if no call uses a
node. Build the distinguishing mask during the first-code
pass, then read each eligible key again to form its sketch.
For the same 46 inputs as the [residual forecast](../../bench/results/role-prefix-panels/residue-forecast.json),
that adds 39,072 ordinary and 2,416 supplemental ID reads.
A lazy builder or more compact storage would need separate
pricing.

The following are arithmetic projections. Replace each
`multiple_tests` subtotal with exactly one lookup for each
`multiple`. Leave the first filter and singleton rule
unchanged.

| Charge | Ordinary | Supplemental |
|---|---:|---:|
| Calls needing the exact fallback | 245,128 | 250 |
| Prior full-ID tests on those calls | 679,534 | 430 |
| Full-ID tests after refinement | 3,456,388 | 6,051,862 |
| With this fallback instead of Hull | 3,021,982 | 6,051,682 |
| Scalar ID payload saved, bytes | 3,475,248 | 1,440 |
| Extra node references at 40 bytes per call | 9,805,120 | 10,000 |

Each triggered call also needs one sketch extraction and one
or two packed rank tests. The portable loop iterates once per
distinct distinguishing bit, at most 15 times for each sketch.
The 40-byte row assumes a full descriptor read on each trigger.
Such a charge already reverses the logical payload gain before
preparation. Register reuse or
hardware extraction may change the balance. This analysis
makes no prediction of CPU time, actual misses or a faster
end-to-end query. The same analysis applies to the original
coarse filter with its larger unchanged singleton subtotal.

## Verification

The tests check all 221,157 subset-query combinations of 13 odd
keys and queries from 0 through 26, then try full-width extremes,
maximal 15-bit sketches, random clusters and inactive equalities.
The lookup accepts the original ID reader only as `FnOnce`.

```sh
rustc --edition=2021 --test -O -C overflow-checks=yes -D warnings docs/vldb/role_fusion.rs -o /tmp/fusion-tests
/tmp/fusion-tests
```
