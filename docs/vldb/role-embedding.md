# When literal bit positions change

The [fixed packing experiment](role-packing.md) assumes that only
four high and 28 low bits of an ID can vary. Here a single code is
shared across all cursors of a request. It grows on positive arrivals
without renumbering old entries. This is a model for another width
policy. It has no worker or elapsed-time result.

```text
Before   arrived term -> fixed tag and offset -> narrow or widen
After    arrived term -> common reference and growing coordinates
                          -> stable code -> ordinary narrow membership
                          -> no fit      -> widen this cursor
```

## Two exact width tests

Take the first admitted 64-bit value as reference $a$. For each
subsequent value $x$ form $y=x\oplus a$. The **position test**
allocates a code bit for every varying position of $y$, in order
of first observation. Old codes still have zero in each new
coordinate, so they stay valid. Admit a value that needs several
positions only when they all fit. The exact width for copying
positions back onto a fixed background is the number of varying
positions in the set. Every omitted varying position would always
decode to its fixed background value. One can represent the order
with one byte per position plus the reference, count and optional
mask. Prior work uses discriminative bits and extraction masks
to search [HOT nodes](https://dbis-informatik.uibk.ac.at/sites/default/files/2018-06/hot-height-optimized.pdf#page=6).
Here decoding must recover the entire literal.

The **affine test** permits an XOR combination of arbitrary fixed
columns $v_j$ in place of individual positions. For nonempty set
$X$ the minimum code width among such decoders is

$$
 d(X)=\operatorname{rank}_{\mathbb F_2}
             \{x\oplus a:x\in X\}.
$$

Indeed the columns span every pairwise difference, whatever the
chosen reference. Conversely eliminate each difference in order of
column insertion. For a stored column use its highest one as pivot.
If that pivot is set in the residual, XOR the column into the residual
and set its code bit. Each new nonzero residual has zeros at all
previous pivots. Append it as the next column and set the new bit
if the width allows. Consequently subsequent columns never reintroduce
earlier pivots, and the decoder XORs exactly the reference and the
selected columns. The first nonzero column in any nonempty combination
proves independence at its pivot. Thus precisely $d(X)$ columns
suffice for every insertion order. This is ordinary binary elimination.

A 32-bit affine code always fits 33 distinct IDs. A reference and its
33 single-bit variations need 33 bits, so the guarantee is sharp over
arbitrary 64-bit IDs. A membership check uses the current code without
adding coordinates. Being representable does not certify presence.
For instance 1, 2 and 4 also span 7 affinely, but a cursor may never
have returned it. Keep the separate membership test. Both narrow
cursors can compare codes directly if they share one encoder. Numeric
code order is unrelated to term order. Compare original IDs for all
ordering operations.

A request can store up to 32 columns in 256 bytes and add an
eight-byte reference, occupancy and width information. That shared
cost alone exceeds the old positive-set payload of some small requests.
Eliminating against 32 columns per arrival can also be expensive.
The affine test is optimal only within its decoder family. It does
not minimize the number of cursors requiring a wider label.

## Census and adverse controls

The [alphabet ledger](../../bench/results/role-prefix-panels/literal-domains.json)
covers distinct subject and object IDs, including unvisited ones. A
whole-alphabet fit ensures all substreams fit. Failure on the whole
alphabet cannot establish a spill on a particular search.
For the original domains the two widths agree. Setting bit 32
on just the final ID or the upper half adds one position on each
ordinary domain. Setting it on every ID changes only the background.

| Input | Distinct | Original bits | Echo positions | Echo affine | Unit affine |
|---|---:|---:|---:|---:|---:|
| Skew | 500,000 | 19 | 57 | 19 | 51 |
| Citations | 27,770 | 15 | 45 | 15 | 47 |
| Ontology | 38,092 | 16 | 48 | 16 | 48 |
| Compact | 235,941 | 19 | 54 | 18 | 50 |
| Expanded | 937,254 | 21 | 60 | 20 | 52 |

Both artificial orders below assign strictly increasing 64-bit symbols
to endpoint ranks $i=0,\ldots,N-1$. They test the representation,
including symbols that may violate the native RDF tag convention.
There is no claim that a physical dictionary assigned these IDs.

* Echo repeats the binary representation of $i$ at offsets 0, 21
  and 42 for $N\le2^{21}$. Each of $\lceil\log_2 N\rceil$ bit
  positions varies three times. Repetition is linear and injective,
  so affine rank is just the original width.
* Unit stores $i$ in the high 32 bits and one low bit at $i$ for
  $i<32$, otherwise zero below. The first 33 terms are affinely
  independent. With rank 32 as reference the first 32 differences
  have private low bits. Later high differences start with 1 through
  31, then 96 through 127, then 64. These introduce five directions,
  a sixth and a seventh, followed by one per new high bit. Thus
  for $N\ge97$ the rank is $32+\lceil\log_2 N\rceil$. Every domain
  with at least 34 terms fails first at term 34 in this sorted order.

The ten supplemental domains and five ordinary domains all fit 32
positions on the four registered width variants. Affine coding adds
no width benefit on the five original domains. Echo fits the affine
limit on every domain and violates the position limit on five.
Unit violates both limits on eleven domains.

```sh
python3 -B -m unittest docs.vldb.test_role_embedding
python3 -B -m docs.vldb.role_embedding
python3 -B -m docs.vldb.role_embedding "$ROW_ROOT" > literal-domains.json
cmp literal-domains.json bench/results/role-prefix-panels/literal-domains.json
```

The [tests](test_role_embedding.py) independently enumerate XOR
closures on 1,680 ordered samples under each width zero through three,
checking every old code even after refusal. The [census](role_embedding.py)
validates the two synthetic formulas and the packed source checksums.
Only the last two commands require original row snapshots.
