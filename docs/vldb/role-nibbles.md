# Recovering the shift from the first byte

Can a 32-byte descriptor disambiguate several equal codes in one
operation? The [previous refinement](role-residue.md) could reject
one candidate but sent multiple candidates to the search tree.
The new alternatives keep the same ranked owners, expose the shift
without a separate field and preserve the active suffix. Both are
forecasts from the original IDs, independent of any new worker.

```text
earlier     16 seven-bit codes + origin + shift and singleton refinements
Leading     16 byte codes, shift in first byte + origin
Precision   Leading + two halves, each with eight low nibbles
            first bucket -> intersect live mask -> load only matching halves
                         -> narrower interval -> credit, test ID or use Hull
```

## One more bit per byte

As in the [original code](role-byte-guard.md), let $s$ be the
smallest nonnegative shift for which the spread divided by $2^s$
rounds down below 126. With minimum $a$, set $o=\max(0,a-2^s)$
and $d(x)=\max(0,x-o)$. Define

$$
z(x)=\min(4095,\lfloor32d(x)/2^s\rfloor),\quad
H(x)=\lfloor z(x)/16\rfloor,\quad L(x)=z(x)\bmod16.
$$

Compute $d$ by unsigned saturating subtraction. To avoid overflow
first shift right by $\max(0,s-5)$, cap at 4095, then shift left by
$\max(0,5-s)$ and cap again. The old code is $z$ shifted right
by five. Valid stored keys therefore have $H\le253$.
For the first key $a-o\le 2^s$ and **$H(a)\le2$**. Its two least
significant bits suffice. Store $s$ in the other six bits of byte
zero. Decode $s$ before clearing those bits for the packed search.
Use little-endian lanes padded with 255 and an eight-byte origin.
A `repr(C)` layout with a 16-byte array and a `u64` occupies
24 bytes with eight-byte alignment on the checked target. Add
two `u32` fields holding the nibbles at offsets $4(i\bmod8)$
to obtain 32 bytes. Charge two descriptors per request, even on
the wide fallback.

**Unsigned packed comparison.** Let $T$ mark the top bit of
every lane, and $A,B$ be two words containing the lane values.
Form the following masked word.

```text
D = (A | T) - (B & ~T)
M = ((~A & B) | (~(A ^ B) & ~D)) & T
```

The subtraction cannot borrow across a lane because the
minuend's high bit is set and the subtrahend's clear. Unequal high
bits determine order directly. Equal high bits defer to the high
bit of $D$, set exactly when the low part of $A$ is at least the
low part of $B$. Thus `popcount(M)` counts strict inequalities.
Swap operands to count the opposite order. This is a specialization
of [broadword comparison](https://vigna.di.unimi.it/ftp/papers/Broadword.pdf#page=7)
to the monotone [two-stage lookup](role_nibbles.rs).
Significance-ordered partial-key comparisons are also established
in [ByteSlice](https://www.cs.cmu.edu/~15721-f24/papers/ByteSlice.pdf#page=6).

## Exact decisions and fewer scalar tests

Broadcast $H(x)$ and obtain its equal interval $[l,r)$ by two
packed tests. Count from zero on the left and down from 16 on
the right. Intersect the interval with the live mask.
No live match settles the miss. Advance to the right cut
clipped to the roster and at least the prior cut. Otherwise
Leading uses the ordinary singleton or multiple-candidate rule.

Precision, when at least one live candidate remains and $s>1$,
loads only the four-byte halves intersecting the **original**
interval $[l,r)$. Even a sole live candidate can lie inside a
physical interval touching both halves. Restrict both the stored
and the broadcast low nibbles to that interval, zeroing the rest.
The active portion of the roster has no padding here because a
stored key matched the high byte. The low nibbles within the
interval are ordered. Increase $l$ by the number strictly
smaller and decrease $r$ by the number strictly larger. Intersect
with the same live mask. This is the exact equal-$z$ bucket,
including all ties. The next decision again uses the ordinary
empty, singleton or multiple rule.

**Exact shortcut.** A low saturation cannot alias a stored
code. If $o>0$ the first stored high byte is two, so an
underflow returning zero misses all stored keys. When $o=0$ no
unsigned ID underflows and an actual zero key may match.
Upper saturation gives 255, strictly larger than any stored
high byte. Equality of $H$ therefore forces exact ID equality
for $s\le1$. Equality of $z$ does the same for $s\le5$.
On such a singleton credit the owner and advance past it
without reading its ID. For larger shifts use the full ID to
decide both equality and the next cut. A metadata hit still
counts in the boundary or interior payment class. Only a paid
interior equality increments `lookup.exact`.

**Pointwise comparison.** The high-byte buckets refine the old
seven-bit buckets. The full codes refine both the high bytes
and the earlier singleton refinement. Indeed $z$ shifted right
by two gives the old ten-bit rank when $s\ge3$. At lower shifts
both the earlier exact case and $z$ separate the IDs.
Hence an earlier empty live bucket cannot gain a match.
A former singleton can only remain the same or disappear.
If the earlier refinement avoided the test by separating the
IDs, the new code also separates them. If it avoided the test
on an exact hit, $s\le3$ and the new code also proves equality.
A former multiple either retains the same [Hull](role-live-hull.md)
fallback on the **original** live suffix or pays at most one
scalar comparison. The fallback always had at least one.
Thus Precision never pays more scalar ID comparisons than
either Leading or the earlier singleton refinement on any
lookup. Leading alone can lose to that refinement.

The argument compares the original live suffix and the
returned credit. In each direct case all live ranks outside
the final equal interval have their correct strict order
against the query. The cut leaves exactly the viable IDs
greater than the arriving ID. As in the earlier byte filter,
this invariant survives later arrivals and different targets.
A numeric cut in an inactive gap may differ. Neither code
changes the literal arrival clock or its independent handling of
nonleader aliases. The same fallback applies on empty live masks,
long axes and requests outside the two-sided 128-owner limit.

## Forecast on 46 fixed inputs

The [original-ID observer](role_nibbles.py) reconstructs the
[earlier payment classes](role-payment.md) and their exact
prior price before retaining new prices. It reads original
IDs even for shortcuts to verify them. Only the hypothetical
worker can omit those reads. Every projected credit and
remaining live suffix was checked on the original ordered
calls. The [frequency packet](../../bench/results/role-prefix-panels/nibble-calls.json.gz)
retains both alternatives and the full cost of every fallback.

| Count | Ordinary | Supplemental |
|---|---:|---:|
| Requests | 1,248 | 960 |
| Filter calls | 626,028,162 | 76,734 |
| Original seven-bit ID tests | 20,932,132 | 6,077,914 |
| Original if shift-zero hits need no ID | 20,932,132 | 6,052,570 |
| Three-bit singleton refinement | 3,456,388 | 6,051,862 |
| Leading, retain scalar equality test | 10,962,044 | 6,077,704 |
| Leading, use exact shortcut | 10,962,044 | 6,051,990 |
| Precision, retain scalar equality test | 934,798 | 6,077,704 |
| Precision, use exact shortcut | 934,798 | 6,051,432 |
| Leading multiples | 69,804 | 0 |
| Precision multiples | 560 | 0 |
| Read one low half | 10,763,762 | 558 |
| Read both low halves | 80 | 0 |

All filtered ordinary lookups have $s\ge6$. All filtered
supplemental calls have $s\le2$. The latter panel spends
6,051,432 scalar tests on long axes regardless of the filter.
Leading raises the scalar charge versus the singleton refinement
on 836 ordinary requests. Precision reduces it on 1,208 and ties
on 40. Its remaining 560 multiple fallbacks illustrate the
failure case. For example, on keys $0,1,2,3,2^{64}-1$ all
four low keys share even the refined code.

### Accounting for both loads and shifts

The [prices](../../bench/results/role-prefix-panels/nibble-forecast.json)
assume the original minimum, maximum and code-building pass.
No second setup pass is required. Leading uses 48 bytes per
request and Precision 64. Neither requires a separate shift word.
Preparing codes, extracting the shift, the unsigned lane masks
and additional nibble comparisons still cost instructions.
An eight-byte original ID and a four-byte optional word are
priced separately. The following ordinary comparisons use
logical field widths.

* Precision saves 2,521,590 full-ID tests against the previous
  refinement, or 20,172,720 requested bytes.
  Loading one or two low halves as needed costs 43,055,688 bytes.
  With all previous metadata resident in registers and all new
  low halves loaded, this adds **22,882,968** bytes. In this
  comparison 828 requests regress.
* Charge the previous design its conditional low-half loads
  while keeping its shift in a register. Precision now saves
  **29,227,328** bytes, with 60 regressions. Loading a full
  eight-byte nibble field instead would cost 86,110,736 bytes.
* Charge the old shift separately at four bytes per filter call
  and keep the previous conditional loads. Precision then saves
  **2,533,339,976** requested bytes. Shift loads account for
  2,504,112,648 of those bytes.

`precision_saved_payload` in the price file charges the old shift
only. `versus_conditional` also charges its low half when needed.
`versus_conditional_register` omits the old shift charge.
Actual register lifetimes, adjacent loads, cache lines and elapsed
times require a physical experiment.

## Replay

Canonical expanded SHA-256 is
`76502558edbbc026d190d622d1a5405f5059a231a3fd6e34fae23699137ea025`.
The standalone tests cover every unsigned byte and nibble pair,
both saturated ends, all 59 shifts and all 65,536 active subsets
of a 16-key roster. Verification uses wider arithmetic.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_nibbles
python3 -B -m docs.vldb.role_nibbles_profile | cmp - "$r/nibble-forecast.json"
python3 -B -m unittest docs.vldb.test_role_nibbles
rustc --edition=2021 --test -O -C overflow-checks=yes -D warnings docs/vldb/test_role_nibbles.rs -o /tmp/nibble-tests
/tmp/nibble-tests
```

With the [original SPO inputs](role-live-hull.md) under `D`,
rebuild both alternatives without a native query worker.

```sh
python3 -B -m docs.vldb.role_nibbles "$D" > nibble-replay.gz
gzip -dc "$r/nibble-calls.json.gz" > nibble-reference.json
gzip -dc nibble-replay.gz | cmp - nibble-reference.json
```
