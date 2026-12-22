# Three more bits on a singleton candidate

The [first byte](role-byte-guard.md) leaves one possible rank on
20,252,598 ordinary arrivals. Many of these still miss. Comparing three more bits before
loading the full ID can resolve the order. Store those bits beside
the shift. This is a refinement of the same
byte test, based on familiar multibyte
[early termination](https://www.cs.cmu.edu/~15721-f24/papers/ByteSlice.pdf#page=6)
and [partial keys](https://sigmodrecord.org/publications/sigmodRecord/0106/pdfs/Main-Memory%20Index%20Structures%20with%20Fixed-Size%20Partial%20Keys.pdf#page=3).
The cost comparison here includes the extra metadata.

```text
ByteHull   one candidate -> full ID
refinement one candidate -> residuals differ  -> strict order
                         -> equal, shift <= 3 -> exact hit
                         -> equal, shift > 3  -> full ID
both       no candidate  -> miss
           many or >16 present -> ordinary Hull on the original live suffix
```

Keep the saturated code, placement of boundary tests, and
first-round matching interval exactly as before. Put $d(x)$ equal
to unsigned saturated subtraction of origin $o$ from ID $x$.
The additional bits are

$$
r(x)=\left\lfloor d(x)/2^{\max(0,s-3)}\right\rfloor\bmod 8,
$$

where $s$ is the same coarse shift. Rank $i$ owns bits $3i$ to
$3i+2$ of a 64-bit word. Put $s$ in bits 48 to 53. Bits 54 to
63 remain zero. For a 16-key roster the highest residual ends
at bit 47. The maximum shift is 58. No unaligned access or
layout niche is needed. Store the lane bytes in an array, the origin in one
64-bit field and the metadata as two 32-bit halves. As with
ByteHull that is 32 bytes per axis under eight-byte alignment
and 64 bytes per request. Requiring 16-byte alignment of the
lane array itself may introduce padding in a containing struct.
There are no new persistent cursor fields.

## Why it works

Consider a query ID $x$ and the sole live rank $i$ whose coarse
code agrees. Write $a$ for the ID at that rank. A query whose
unsigned subtraction underflows cannot be in this case. If
$o>0$, the smallest stored key is $o+2^s$ and the smallest
coarse code is one. If $o=0$, subtraction cannot underflow.
Likewise $x$ cannot have reached the top code 127 since all
stored codes are at most 126. Hence the shared code is the exact
integer quotient of $x-o$ and $a-o$ by $2^s$.

For $s\ge3$ the residual identifies one of eight ordered
subintervals of that bucket, each of width $2^{s-3}$. For
$s<3$ the two displacements are in the same aligned interval
of width $2^s$, hence in a single block of eight. Their last
three bits give their exact order. Thus different residuals
always separate the two IDs correctly. Equal residuals imply
equal IDs for $s\le3$, even when the code itself is zero.
For larger shifts, an equal residual still needs the original
comparison. For example, two consecutive IDs aligned inside
one 16-wide bucket can share all ten inspected bits.

An inactive matching code can neither issue credit nor
invalidate the argument. The candidate's full relation to $x$
is exactly as in ByteHull. The next cut, active suffix, payer
and actual comparison under a fallback are unchanged, including
when the next target differs. The result does not extend by
testing a single arbitrary rank in a multiple-candidate bucket.

We classify each original singleton logically as before. Count
`examined`, `different`, `resolved` and `remaining` before the
actual ID lookup. The first equals the sum of the latter three.
`resolved` denotes an exact equality with $s\le3$. Only
`remaining` incurs a scalar ID test. Metadata equality at an
interior rank does not increase the paid `lookup.exact` count.


## Frozen forecast

The [new observer](role_residue.py) reads the original 64-bit
ID to assert the order of every predicted shortcut. The priced
implementation can skip that read. It uses the same 46 SPO
inputs as ByteHull, with Stream priced separately from Marks.
Project the [singleton subdivisions](../../bench/results/role-prefix-panels/residue-calls.json.gz)
back to the exact ByteHull histogram to check every remaining
lookup state and prior count. No frequencies were inferred by
dividing buckets uniformly.

| Event or charge | Ordinary | Supplemental |
|---|---:|---:|
| Requests | 1,248 | 960 |
| Filter calls | 626,028,162 | 76,734 |
| Sole candidates examined | 20,252,598 | 26,052 |
| Different residuals | 17,475,744 | 30 |
| Equal, all bits covered | 0 | 26,022 |
| Equal, original ID needed | 2,776,854 | 0 |
| Full-ID tests from multiple candidates | 679,534 | 430 |
| Full-ID tests on long axes | 0 | 6,051,432 |
| Full-ID tests, ByteHull | 20,932,132 | 6,077,914 |
| Full-ID tests, refinement | 3,456,388 | 6,051,862 |
| Requests with fewer full-ID tests | 1,136 | 728 |

The [forecast](../../bench/results/role-prefix-panels/residue-forecast.json)
retains the breakdown by policy and payment category. For
example, on the ordinary Reverse requests, 14,884,288 ID tests
fall to 2,046,942. On supplemental Forward requests, the same
change saves only 250 of the previous 3,266,920 tests. A dense
cluster in one large range can defeat both stages. On keys
$0,1,2,3,2^{64}-1$ with only 1 and the maximum key live, an
arrival of 2 pays for both stages and still needs the ID.

### Price of the extra bits

In an implementation preparing both codes in the same pass,
each ordinary request still pays 64 bytes for two descriptors.
The 39,072 ordinary ordered positions require 44,064 ID
references during preparation. The corresponding supplemental
figures are 2,416 and 5,488. The observer keeps independent
passes for verification. A second preparation pass would add
one ID read per prepared position. The first filter still
requires its packed word, origin and shift.

The 17,475,744 eliminated ordinary ID tests correspond to
139,805,952 bytes of eight-byte payload. Several metadata
loads are possible.

* Keeping the metadata word in a register after reading the
  shift adds no second load. Widening a four-byte shift load
  to an eight-byte metadata load on every filter call would
  itself add 2,504,112,648 bytes.
* Even if the shift already used a full word, reading that
  word again for every singleton would cost 162,020,784
  additional bytes.
* Store high and low halves separately. Always read the high
  half for the shift, with no extra width. Fetch the low half
  on singleton lookups and concatenate before extracting the
  three bits. This handles rank 10 across the split. Charging
  all singleton lookups the extra four bytes costs 81,010,392
  bytes and leaves 58,795,560 bytes of net ordinary savings.
  By this price 512 requests improve, 32 tie and 704 regress.
  On supplemental requests 728 improve, 232 tie and none
  regress, for a net 104,208 bytes saved.

These are explicit field widths and logical references under
specified load rules. A compiler may merge or split accesses.
The counts give no cache-traffic or elapsed-time guarantee.

## Replay

The expanded canonical subdivisions have SHA-256
`3c6f6ae2896c0f8cf91d86e5da17f91cfeff8e28bc99d443a6bbcb637f31239d`.
Check the model, frequency conservation, arithmetic near zero
and both word ends, and the split layout on a 64-bit host.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_residue
python3 -B -m docs.vldb.role_residue_profile | cmp - "$r/residue-forecast.json"
python3 -B -m unittest docs.vldb.test_role_residue
rustc --test --edition=2021 -C overflow-checks=yes docs/vldb/test_role_residue.rs -o /tmp/residue-checks
/tmp/residue-checks
```

For regeneration from the same [original inputs](role-live-hull.md)
under `D`, compare canonical bytes after decompression.

```sh
python3 -B -m docs.vldb.role_residue "$D" > residue-replay.gz
gzip -dc "$r/residue-calls.json.gz" > residue-reference.json
gzip -dc residue-replay.gz | cmp - residue-reference.json
```
