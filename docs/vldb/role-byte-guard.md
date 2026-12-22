# A packed byte filter for the live roster

Most arriving owner IDs in this panel cannot match any remaining
request. A nondecreasing code can often certify a miss and advance
the next search position without loading an individual roster ID.
This is a numerical alternative to [opaque comparison trees](role-leaf-oracle.md).
It requires access to the original 64-bit ID. Applying it to a dense
renumbering of the graph would preserve order but change the predicted
costs.

```text
before   sorted roster + live ranks -> projected Clipped
after    axis -> monotone codes, prepared once
         leader + live ranks -> packed lower and upper bounds
                              -> empty      -> miss
                              -> singleton  -> compare one full ID
                              -> collision  -> projected Clipped
```

## Representation and work

Keep the same ordered owner slots and rank mask. More than 128
owners on either axis, counting the absent class, retains the
earlier fallback. Otherwise use the filter on an axis with 1–16
**present** sorted owners. The absent class has no searchable
position. A long opposite axis does not disable a small one unless
the whole request takes the earlier fallback.

Prepare one 128-bit word, one 64-bit origin and one 32-bit
shift per axis, charged as 32 bytes with 16-byte alignment.
Two fixed inline descriptors cost **64 bytes per request**,
including on inactive arms. No per-cursor allocation is needed.
A presence tag is unnecessary because the immutable roster length
determines availability. This estimate assumes no further fields
and no extra copies. An inline option or heap allocation must be
priced separately if used.

For the smallest and largest keys $a,b$ put $d=b-a$. Take the
least $s\ge0$ such that $\lfloor d/2^s\rfloor<126$. One way to
find it is to start at $\max(0,\mathrm{bitlength}(d)-7)$ and
increment once if the quotient is at least 126. Then $s\le58$,
even with endpoints 0 and $2^{64}-1$. Define

$$
o=\max(0,a-2^s),\qquad
c(x)=\min(127,\lfloor\max(0,x-o)/2^s\rfloor).
$$

Compute each nonnegative difference by unsigned saturating
subtraction. The stored keys have codes at most 126 because
$a-o\le 2^s$. Store one code per byte in increasing rank order
and fill the remaining bytes with 127. When the shift is large,
many keys can map to one byte. The approximation never reverses
two keys.

Let $A$ be this word and $W=\sum_{i=0}^{15}2^{8i}$. Put
$H=128W$ and $Q=c(x)W$. The following two comparisons of 16 lanes
each have no data-dependent control flow in the formulas.

```text
lt = 16 - popcount(((A | H) - Q) & H)
le =      popcount(((Q | H) - A) & H)
same = live & ((1 << le) - (1 << lt))
```

Use at least 17 bits in the shifts. Each byte subtraction adds
128 to its minuend and subtracts at most 127. Hence it cannot
borrow across lanes and its top bit indicates greater or equal.
The first count gives the number of codes at least the query code,
the second the number at most that code. The matching codes are
contiguous in $[lt,le)$. Padding may contribute to $le$ at 127 but
cannot create a candidate in the live mask. Compiler lowering,
branching among the cases and access to full IDs are separate costs.


## Exact decisions

Apply the filter on leader arrivals only. Keep the original last
literal, ownership and direct-answer updates for nonleaders. At
each lookup use $V$, the unseen owners still viable in the current
list, as `live`. If empty, preserve the ordinary no-test path.
Above 16 present keys use [Hull](role-live-hull.md), the projected
Clipped rule. On the remaining lookups use the following cases.

* **No equal-code candidate.** Return a miss. All live ranks before
  $lt$ are smaller, and all at or beyond $le$ are larger. Advance
  the cut to $\max(p,\min(le,N))$, where $N$ is the number of
  present keys and $p$ the old cut. This may cross inactive ranks.
* **One candidate at $j$.** Compare with its original ID $a_j$,
  credit it only on equality, and set the cut to $j+[x\ge a_j]$.
  The test counts as a boundary comparison exactly when $j$ is
  an extreme of $V$. Otherwise it is one interior probe. A
  singleton equality in that interior contributes to `exact`.
* **More than one candidate.** Execute Hull on the original mask
  and spans, with no preliminary full-ID comparison.

**Proof.** For any live rank outside the equal-code interval the
strict order of codes determines the strict order of IDs. In the
singleton case every other live rank is therefore already decided
and the remaining comparison fixes the hit and the order at $j$.
In the miss case even a physical equality at an inactive key
requires no credit. In both cases the next active suffix is
precisely the set of viable IDs greater than $x$. Taking a maximum
with the old cut is safe because earlier ranks were already ruled
out. In the remaining cases the baseline determines that suffix.
This invariant composes through suspensions and a change of target.
At a list boundary reset the cut, keep issued ranks and retain the
unchanged direct evidence rules. No numeric search position is
itself evidence of a literal arrival.

Every nonempty Hull search tests at least one full ID. Thus no
arrival pays more **full-ID comparisons** than Hull. The arithmetic,
lane comparisons, descriptor loads and setup have no such bound.
This statement inherits the Dynamic ceiling of Hull. Unfiltered
collisions can still exceed Finger by more than two.

A concrete negative case is the roster $0,1,2,3,2^{64}-1$.
The first four keys share code zero. With all live, an arrival
of 2 pays for the filter and the entire ordinary search. With
only 1 and the largest ID live, the same arrival tests 1 and
correctly misses. A low code alone cannot establish a hit.

### Precedents

Packed comparisons and quantization are established techniques.
[ByteSlice, Algorithm 1](https://www.cs.cmu.edu/~15721-f24/papers/ByteSlice.pdf#page=6)
uses significance-ordered byte comparisons with early termination.
[ART, Figure 8](https://users.cs.utah.edu/~pandey/courses/cs6530/fall22/papers/trees/leis-icde2013.pdf#page=6)
matches sixteen node bytes in parallel.
[Vigna](https://vigna.di.unimi.it/ftp/papers/Broadword.pdf#page=7)
uses broadword comparisons for ordered selection.
The [VA-file](https://www.cs.utexas.edu/~grauman/courses/spring2007/395T/papers/weberetal1998.pdf#page=9)
uses coarse quantized regions to eliminate full point comparisons.
The specific issue here is preserving both rank credit and a
suspended search's next live suffix under aliasing.


## Forecast before the worker run

The [observer](role_bytes.rs) adds a numerical classification to
the [same sorted SPO replay](role_mask_calls.py). The graph
reader retains the original sorted 64-bit IDs indexed by its dense
ranks. Only those original IDs enter the arithmetic. Projecting
the new [frequency file](../../bench/results/role-prefix-panels/byte-calls.json.gz)
back to ranks and masks must reproduce every earlier outcome count.
A first replay omitted the saturation diagnostic. Adding that
diagnostic and replaying all 46 inputs reproduced those original
eight-way filter counts exactly. The released observer includes it.

The [forecast](../../bench/results/role-prefix-panels/byte-forecast.json)
uses the same inputs as the earlier Hull price. Stream repeats Marks
and is charged as a separate request. Figures exclude the cost of
the experiment's independent answer checks.

| Event or charge | Ordinary | Supplemental |
|---|---:|---:|
| Requests | 1,248 | 960 |
| Leaders at the ordered interface | 779,210,832 | 8,505,894 |
| Empty live masks | 153,182,670 | 2,377,728 |
| Nonempty, more than 16 present on this axis | 0 | 6,051,432 |
| Filter calls | 626,028,162 | 76,734 |
| No equal-code candidate | 605,530,436 | 50,432 |
| One boundary candidate, miss | 19,041,890 | 30 |
| One boundary candidate, hit | 35,726 | 16,806 |
| One interior candidate, miss | 1,153,290 | 0 |
| One interior candidate, hit | 21,692 | 9,216 |
| Multiple equal-code candidates | 245,128 | 250 |
| Full-ID comparisons after a multiple | 679,534 | 430 |
| Full-ID comparisons, Hull | 705,027,352 | 6,156,084 |
| Full-ID comparisons, ByteHull | 20,932,132 | 6,077,914 |
| Of which interior | 1,475,712 | 9,306 |
| Full-ID interior equalities | 27,262 | 9,276 |

The requested filter counters are `filtered`, `clear`,
`edge_miss`, `edge_hit`, `middle_miss`, `middle_hit`, `multiple`
and `long_axis`. Empty masks do not enter `long_axis`.
A fallback uses the ordinary Hull counters, including its skipped
and clamped nodes. The packed filter itself contributes no such
nodes. It can avoid the equality test of an already credited rank.
The counts for activated owners must stay fixed.

All ordinary requests save some full-ID comparisons. Still,
15,988,740 filtered lookups retain exactly the Hull price, and
796 requests encounter a multiple. Among supplemental requests,
752 use the filter at least once, 144 use a long axis and 60
encounter a multiple. These categories can overlap. Sixteen
take the original wide fallback and have no ordered probes.
Only 488 of the 960 save any full-ID comparisons. Long axes alone
account for 6,051,432 unchanged supplemental comparisons.

On ordinary requests 4,735,204 filtered IDs fell below the origin
and 720 had a shifted difference above 127. Another 4,851,888
had an in-range difference in bucket zero. None landed in the
unclipped bucket 127. The corresponding supplemental counts were
29,618, 72, 7,030 and zero. Underflow and high saturation imply
a miss by construction. An in-range zero code can still match.
The forecast charges the two lane operations on all these cases.

### Memory and work can move in opposite directions

There are 2,496 prepared ordinary descriptors, covering 39,072
ordered positions. Reading the minimum, maximum and each code's
source separately adds 44,064 ID references. The supplemental
numbers are 1,536 descriptors, 2,416 keys and 5,488 references.
These are construction costs in addition to existing sorting.
The 64 bytes of descriptor space count once in each request's
footprint. Summing across requests yields neither peak resident
memory nor data transferred.

The ordinary scalar comparisons correspond to 167,457,056 bytes
of requested eight-byte ID payload versus Hull's 5,640,218,816.
A rank lookup may also load an encounter byte. Embedding the
ID and rank maps in aligned slots does not imply a cache miss
per reference. Conversely the packed approach uses a 16-byte
lane word on **every** filtered lookup. Reloading that word once
per call would reference 10,016,450,592 bytes even before ID
payloads, origin and shift. Keeping it in a register would change
that cost. Each call also uses two packed subtractions and two
population counts on 128-bit intermediates, which can each
require multiple machine instructions. These counts do not
measure processor work, cache traffic, physical device reads
or elapsed time.


### Replay

The compressed histogram contains no original IDs. Its expanded
SHA-256 is `8d0df2c7c4fe465b51be96503fd5ebdfd208c1e83a7cfa216fcf2402f229fe48`.
Run from the repository root. The standalone Rust tests validate
actual observer arithmetic on saturation, word extremes, inactive
matches and all roster lengths through 16.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_bytes
python3 -B -m docs.vldb.role_bytes_profile | cmp - "$r/byte-forecast.json"
python3 -B -m unittest docs.vldb.test_role_bytes
rustc --test --edition=2021 -C overflow-checks=yes docs/vldb/test_role_bytes.rs -o /tmp/byte-checks
/tmp/byte-checks
```

The full observer additionally needs the same SPO snapshots and
Rust as the [earlier profile](role-live-hull.md). With `D` their
root, compare uncompressed bytes across gzip versions.

```sh
python3 -B -m docs.vldb.role_bytes "$D" > byte-replay.gz
gzip -dc "$r/byte-calls.json.gz" > byte-reference.json
gzip -dc byte-replay.gz | cmp - byte-reference.json
```
