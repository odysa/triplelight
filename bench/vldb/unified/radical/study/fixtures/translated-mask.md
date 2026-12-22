# Choosing the frame base for masked integer deltas

A page role contains unsigned IDs in several sorted runs. Its
[original frame](separable-wire.md) stores the minimum and packs
the same number of low-order delta bits for each run. On two
[training graphs](../../results/separable/check.md), wide object
deltas alone exceeded the entire earlier axial image. This
isolated extension lets any subset of positions survive and
chooses the additive base jointly with that subset.

```text
Before   IDs → minimum → full delta width → packed runs

After    IDs → estimate ordinary packed length
                     ↓
            two anchors or exact base search
                     ↓
              include the cost of the mask
                     ↓
           ordinary or masked packed runs
                     ↓
              dense comparisons for search
```

Frame-of-reference coding and bit planes are established ideas.
See the [column-store survey, §4.2.4](https://ir.cwi.nl/pub/21772/1900000024-Abadi-Vol5-DBS-024.pdf#page=44)
and [Kim et al., ISCA 2016](https://lph.ece.utexas.edu/merez/uploads/MattanErez/isca2016_bpc.pdf).
Our narrow question is how to minimize the exact union of occupied
delta positions over every nonwrapping base, including ties and
the fee for a shared mask. No general compression priority follows.

## A bounded dynamic program

Let V be a nonempty set or multiset of N unsigned W-bit integers
with minimum m. Choose an integer B between zero and m. The
residuals are v−B. Let M be their bitwise OR. Pack each residual
by keeping the bit positions of M, in order. Every bit outside
M is zero. The inverse deposits these packed bits and adds B.
Unsigned order is preserved because the highest differing bit
must be retained.

**Theorem.** In O(NW+W²) word operations and O(W) working words
there is a deterministic algorithm minimizing popcount(M).
It returns the greatest base in a tie. It needs no table over
the integer universe. The arithmetic uses unsigned W-bit words
and O(log W)-bit counts.

Write d=v−m and x=m−B. Residuals are d+x. For bit j let U=2^j
and t=x mod U. If the jth bit of x is one then that position
is occupied in the residual of m. If it is zero, all residuals
have zero there precisely when

    lo ≤ t < hi,
    lo = max({0} ∪ {U−(d mod U) : bit j of d is one}),
    hi = min({U} ∪ {U−(d mod U) : bit j of d is zero}).

Indeed the carry from the low j bits is one exactly when
t≥U−(d mod U). For each d, clearing the bit requires a carry
equal to its original jth bit. An empty interval forces a
paid position. The interval costs at most N inspections.

For 0≤t<2^j let F_j(t) return a pair minimizing the number of
occupied positions from j upwards, breaking ties by the smallest
upper part of x. That part includes zeros below j. The lower j
bits are fixed to t. Infeasibility is larger than every pair.
At j=W the cost and upper part are zero for t≤m, infeasible
otherwise. Descend to j=0 using lexicographic minimum and
componentwise addition.

    F_j(t) = min(
        F_(j+1)(t)   + ([t outside the interval], 0),
        F_(j+1)(t+U) + (1, U)
    ).

The two cases are the exhaustive bit choices. Lower costs do not
depend on this bit or higher ones, so no omitted suffix can improve
the chosen pair. F_0(0) gives both optimum width and smallest x.

Represent each function by its constant segments, retaining
segment starts. If F_(j+1) has s segments, the two restricted
halves have at most s−1 internal breakpoints between them.
Folding the second half onto the first and adding at most two
interval endpoints creates at most s+2 segments for F_j.
Taking the minimum of two constant pairs does not create a
new breakpoint inside an interval. Merge both increasing lists
and the two endpoints by a single scan, coalescing equal adjacent
pairs. F_W has at most two segments. Keeping just two buffers
of 2+2W entries proves the claimed bounds. No value 2^W must
fit a word. At m=2^W−1 omit the infeasible terminal segment.

This objective can differ by arbitrarily many bits from the
minimum base and the bitwise AND anchor. For g≥3 take

    V = {2^g, 2^(g+1)−1}.

Both simple anchors coincide and need g positions. B=2^g−1
gives residuals 1 and 2^g and needs two. One is impossible
because the difference is not a power of two. At g=63 and two
runs, the ordinary 16 bytes of deltas become one packed byte
plus eight mask bytes. The header base costs the same in both
images. The result is a seven-byte saving.

## Search without expanding each code

Consider a threshold v≥B and let t=v−B. If t uses no missing
position it is representable. Its packed code supplies an exact
bound. Otherwise let j be its highest set position outside M.
Then the largest representable residual below t agrees above j,
has zero at j, and sets all available bits below j. Its packed
code is the projection of t with its low j+1 bits set to one.
Thus one mask projection gives the predecessor and an equality
flag. A dense binary search uses strict or inclusive comparisons
on these codes. Targets outside the base and saturating B+M
envelope can skip the page entirely. The implementation
extracts or deposits contiguous bit runs in software and has
no CPU-feature requirement.

## Wire, effort and checks

With `build anchors`, compare the page minimum and bitwise AND
of the role values. The latter removes common one positions
without borrowing. With `build optimal`, perform the full search
and also report improvement over those two anchors. Existing
policies still write `TLSG0001`. The new tag is `TLSG0002`.
The low seven header bits 0–64 mean an ordinary frame.
Values 65–127 mean masked widths 1–63 after subtracting 64.
A masked lane prefixes its packed runs by its eight-byte mask.
All mask bytes are payload. Each masked probe of a page header
pays those eight additional bytes. Directory, run starts,
packet topology and orientation stay unchanged.

Let R be the run count, b the ordinary width and f the proposed
width. Store a mask precisely when

    8 + ceil(R f / 8) < ceil(R b / 8).

An ordinary width with length ≤8+ceil(R/8) skips optimization
because nonconstant projections need at least one bit.
Width zero remains ordinary. All other optimized lanes pay
both anchor scans. Optimal additionally evaluates up to WN
carry comparisons, skipping further comparisons after an
empty interval, and a bounded number of breakpoint transitions.
The `translation` build record includes roles, runs, anchor
comparisons by role, inspected carry conditions, searches, fold
events, maximum retained segment count, strictly narrower masks,
chosen masks, net bytes saved and the net component beyond the
two-anchor comparison. The two 130-element event arrays require
6,240 bytes when an event occupies 24 bytes. Temporary buffers
are released between lanes. Masks win only on image bytes.
Query instruction costs and extra build CPU may dominate.

Reopening checks mask width, full use of its positions, actual
delta reconstruction without overflow, strict savings, packet
order and padding. Reopening need not prove optimality. The
[Python model](translated_mask.py) agrees with every allowed
base on 129,859 small sets and another 1,536 bounded-minimum
full-width cases. It finds 18,530 strictly narrower optima than
both anchors in the small-set panel, before charging the mask.
These are unweighted synthetic instances. It also verifies all
65,536 eight-bit mask and threshold pairs. Rust unit tests
exercise all nonempty subsets of 0–15, the actual seven-byte
gain, damaged metadata, multi-page searches with discontiguous
masks and thresholds in missing bits.

```sh
python3 -B study/fixtures/translated_mask.py
rustc +1.100.0 --edition=2021 -O -C overflow-checks=on -D warnings \
  --test study/separable.rs -o /tmp/sep-masks
/tmp/sep-masks --test-threads=1
```
