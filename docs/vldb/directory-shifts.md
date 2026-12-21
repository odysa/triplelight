# Reverse-list access with a small public codebook

The [directory rate argument](directory-rate.md) uses a cover of all
possible blocks. Its tables are expensive. Can a small family of
cyclic shifts and a few corrections preserve the guarantee cheaply?
We test one precise version. It can **reduce the directory while
increasing total storage**. On all fifteen inputs, at least one
control beats every tested shift table on total bytes. Two controls
were added after inspecting the first results.

## Scope and contract

Use one predicate and one subject per target. The $C$ possible
subject IDs are public and numbered $0,\ldots,C-1$. A block has
$m=64$ distinct targets, in ID order, and thus 64 edges. A complete
reverse answer is one rank. Every query must be exact and at least
$t$ per block must finish with at most $b$ **payload bits**.
The pre-read directory, including every graph-specific field read
for free in this model, is charged in the image. The same image
contains all the data needed to recover the ranked graph.

This is a fixed-degree ID experiment. It excludes RDF dictionaries,
sorting, external I/O, a forward reader, the six ordered views,
SPARQL semantics and a query runtime. The bit decoder in Python
extracts fields from bytes. A fast answer in this model can still
access a large directory, touch two payload bytes for one field or
miss in cache. The experiment provides no timing comparison.

```mermaid
flowchart LR
    subgraph Full[Full covering argument]
        I[All possible input words] --> T[Precompute covering centers]
        T --> A[Center ID plus tags and residuals]
    end
    subgraph Small[Bounded public family]
        W[One input word] --> C[Try a fixed set of shifts]
        C --> P[Find shortest sufficient prefix]
        P --> H[Prefix high digits in directory]
        P --> J[One payload field per column]
        J --> F[High and low digits or shift hit]
        J --> E[Suffix miss]
        E --> R[Decode indexed residual]
    end
```

## A sharp bound with no table

Set $B=2^b<C$, $L=C-B+1$, $H=\lceil C/B\rceil$, $q=m-t$.
A constant shift $a$ assigns the $B-1$ ranks starting at $a$ modulo
$C$ to distinct non-sentinel fields. The remaining $L$ ranks get
the sentinel $B-1$ and a residual digit. Promote a prefix of $p$
columns. For each promoted rank $x$, store $\lfloor x/B\rfloor$
in the directory and $x\bmod B$ in its field. All $B$ field values
are literals for a promoted column.

**Proposition.** For all words, some constant shift suffices with

$$
 n=\min\left(m,\left\lfloor\frac{C(q+1)-1}{L}\right\rfloor\right),
 \qquad p=m-n.
$$

This prefix length is tight for the policy allowing one constant
shift on the suffix and promotion of an initial segment only.

**Proof.** Across $C$ shifts the suffix of length $n$ contributes
exactly $nL$ misses. One shift has at most
$\lfloor nL/C\rfloor\le q$ misses. Conversely, if $p>0$, assign
symbol $j$ to exactly

$$
 \left\lfloor\frac{(j+1)(n+1)}{C}\right\rfloor-
 \left\lfloor\frac{j(n+1)}{C}\right\rfloor
$$

of the last $n+1$ columns. These counts sum to $n+1$. Extending
the formula periodically, every cyclic interval of $L$ consecutive
symbols contains at least $\lfloor L(n+1)/C\rfloor=q+1$ positions.
The misses of any constant shift form such an interval. A shorter
prefix therefore fails. $\square$

The implementation chooses the first sufficient shift by sliding a
window across a suffix histogram. This takes $O(m+C)$ scalar work
and $O(C)$ counters. It stores the shift jointly with the high digits
in $\lceil\log_2(CH^p)\rceil$ directory bits. The payload takes
$mb+\lceil q\log_2 L\rceil$ bits. All ranks recover by adding the
shift modulo $C$ or recombining the high and low digits. A miss may
require scanning the earlier suffix fields to find its residual.
We allocate $q$ base-$L$ digits even when fewer suffice.

For $C=3,b=1,t=32$ we have $n=49,p=15$. The block needs just
17 directory bits. Any state promising the identity of at least
32 fast coordinates in advance requires at least
$\lceil32\log_2(3/2)\rceil=19$ bits in the worst case by the
[promised-set bound](navigation.md). The identities may depend on
the state in that bound. Here the suffix probe can change whether
an answer is fast. The entire block still takes $17+96=113$ bits.
A promised-set control below uses 26 directory and 83 payload bits,
109 in total. These exact bit counts exclude the common file header.

## Bounded tables and corrections

Each public center gives an offset $a_j$ for each position $j$.
The first $\min(K,C)$ centers are constant shifts starting at zero.
We fill any remaining centers with independent draws from a fixed
pseudorandom stream. The file includes *all* centers at
$Km\lceil\log_2 C\rceil$ bits. They can be read without reproducing
the generator. Each column uses $x_j-a_j\bmod C$ on the suffix.

For each center, mark positions outside the fast support. Choose the
shortest promoted prefix leaving at most $q$ marks on the suffix,
breaking ties by center index. Such a prefix always exists because
promoting $t$ leaves just $q$ columns. Every position on the promoted
prefix is fast. Only the remaining marks consume residuals. The
result has at least $t$ fast answers on every block, even for $K=1$.
When $K\ge C$, the constant shifts ensure the promotion bound above.

For construction we precompute one $m$-bit match mask per center and
symbol. Combining masks with the positions of the distinct input
symbols gives the miss bitmap. Each trial takes $O(d+\log m)$
word operations for $d$ distinct symbols when the bitmap fits in
a word. Binary search on prefix length tests suffix populations.
Stop at the first zero-length solution. The mask scratch alone
occupies $KCm$ bits in a packed implementation, 512 KiB when
$K=C=256$. The Python check uses more memory. The trial count does
not include this setup. The serialized table has a different cost.

The image has a 17-byte header, a center table, fixed-width center
indices, a page directory, correction records and fixed-stride
payloads. Each group of 64 blocks has one 32-bit correction offset
and one 64-bit presence bitmap. For $p>0$ the packed correction stores
$p-1$ in $\lceil\log_2 t\rceil$ bits and the high digits in
$\lceil p\log_2 H\rceil$ bits. Opening any block needs at most 63
earlier correction lengths within the group. Fields are little-endian.
The aligned version instead stores $p$ in a byte, rounds each
high-digit vector, fixed directory and payload up to whole bytes
and uses byte offsets. The packed version uses bit offsets. Both
charge every trailing byte. The header stores alphabet, budget,
target, center count, layout version, block count and correction length.
The prototype requires a positive multiple of 64 blocks and 32-bit
counts and offsets. It expects trusted same-version images.

## Controls and selection order

1. The original fixed prefix promises the first $t$ columns using
   high digits in base $H$ and $b$ low bits each. The $q$ remaining
   ranks are one base-$C$ integer. The ledger labels this layout `0`.
2. After seeing the first results, we added a stronger promised
   control for $C=B+1$. Each group of at most $B$ promised columns
   omits at least one symbol. Put the first missing symbol in the
   directory and encode each member's rank after that symbol, modulo
   $C$, using $b$ bits. The directory needs
   $\lceil\lceil t/B\rceil\log_2 C\rceil$ bits. This is `group`.
   We then ran tightly packed controls and the table-free rotation.
3. After seeing the packed results, we added **mixed**. A constant
   block stores the symbol in the directory. Otherwise, if at least
   $t$ entries are zero, use a 64-bit nonzero mask in the payload
   and reserve $q$ base-$(C-1)$ exception digits. A zero needs one
   bit. All other blocks use the stronger applicable fixed prefix.
   Each page of 64 blocks carries two 64-bit mode masks and two
   32-bit bit offsets. The image includes the same 17-byte header
   size and all rank data.
4. The largest-alphabet skew case motivated **bitmap**. Each block
   has a 64-bit nonzero mask and a 32-bit address in the directory.
   Store the high bits of every nonzero rank minus one in a dense
   directory stream and its $b$ low bits in a dense payload stream.
   Population count locates the rank. Every column is fast. This
   spends 12 bytes per block on the mask and address before storing
   any high bits.

Fixed fields, exceptions and separate high bits have substantial prior
art including [PFOR](https://ir.cwi.nl/pub/15564/15564B.pdf#page=6)
and [FastPFOR](https://arxiv.org/pdf/1209.2137#page=15). The comparison
studies the cost of guaranteeing a fraction of complete list answers
and the amount effectively stored in the directory. It makes no claim
of a new general integer codec.

## Results

Each profile uses 2,048 blocks or 131,072 edges. The triples
$(C,b,t)$ are $(3,1,32)$, $(5,2,48)$, $(8,2,48)$, $(16,3,32)$
and $(256,7,63)$. The generator draws one uniform symbol per column,
mixes a 90% zero point mass with 10% uniform draws on the hot input,
or draws one uniform symbol per repeated block. All rows use the same
ID order within a fixture. The number of independent draws therefore
differs by fixture.

The table reports packed **image bytes**. Promise uses `group` when
applicable and the fixed prefix otherwise. Rotate is the no-table
policy. The four numbered columns are separate fixed center counts.
Each measurement comes from one deterministic image. The table
compares size only.

| $C$ | Input | Promise | Rotate | 1 | 4 | 64 | 256 | Mixed | Bitmap |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | uniform | 27,921 | 28,945 | 30,247 | 29,285 | 29,193 | 31,693 | 28,675 | 35,520 |
| 3 | hot | 27,921 | 28,945 | 24,993 | 25,553 | 27,537 | 31,121 | 24,974 | 25,691 |
| 3 | repeated | 27,921 | 28,945 | 31,399 | 25,553 | 27,537 | 31,121 | 1,297 | 35,673 |
| 5 | uniform | 41,489 | 43,281 | 44,647 | 42,809 | 41,861 | 45,696 | 42,257 | 50,848 |
| 5 | hot | 41,489 | 43,281 | 37,289 | 37,873 | 40,337 | 45,457 | 25,268 | 27,228 |
| 5 | repeated | 41,489 | 43,281 | 42,892 | 37,873 | 40,337 | 45,457 | 1,553 | 51,025 |
| 8 | uniform | 49,169 | 52,753 | 54,151 | 53,732 | 54,341 | 58,701 | 49,937 | 67,624 |
| 8 | hot | 49,169 | 52,753 | 42,921 | 43,505 | 45,969 | 51,089 | 28,611 | 28,900 |
| 8 | repeated | 49,169 | 52,753 | 51,501 | 46,995 | 45,969 | 51,089 | 1,553 | 67,913 |
| 16 | uniform | 65,553 | 77,841 | 78,525 | 77,982 | 79,249 | 85,905 | 66,321 | 86,060 |
| 16 | hot | 65,553 | 77,841 | 75,697 | 76,305 | 79,249 | 85,905 | 49,379 | 30,717 |
| 16 | repeated | 65,553 | 77,841 | 81,099 | 79,848 | 79,249 | 85,905 | 1,809 | 85,585 |
| 256 | uniform | 131,089 | 134,417 | 134,352 | 135,030 | 139,504 | 151,640 | 131,857 | 155,167 |
| 256 | hot | 131,089 | 134,417 | 125,870 | 126,574 | 131,437 | 139,357 | 130,945 | 37,693 |
| 256 | repeated | 131,089 | 134,417 | 126,353 | 126,806 | 127,427 | 135,569 | 2,833 | 155,409 |

Three findings survived byte reconciliation.

* **The control matters.** For $C=5$ uniform, 64 centers first saved
  4,343 bytes against the byte-aligned fixed prefix (47,121 to 42,778).
  The grouped promise cost 43,025, reducing the margin to 247. After
  bit packing the same comparison reversed to 41,489 versus 41,861.
  All centers and query results stayed the same. The 64-center
  construction tested 100,296 offsets over 2,048 blocks and promoted
  5,076 coordinates. The 256-center version reduced promotions to
  449 while its table alone grew from 1,536 to 6,144 bytes.
* **Skew changes the comparison.** No shift table beat the stronger
  packed promise on a uniform profile. A hindsight choice of center
  count beat that promise on eight of ten hot and repeated profiles.
  The later controls eliminated all eight wins. The smallest margin
  was 19 bytes on the hot ternary input. The $C=256$ hot bitmap
  needed 24,576 bytes of masks and addresses plus 1,638 upper bytes,
  11,462 payload bytes and 17 header bytes. Storing more information
  in the directory made the whole image smaller.
* **The online choice is unresolved.** No single control wins every
  profile. Mixed protects the repeated case and spends a page
  directory even where every block uses its fallback. The bitmap
  helps on the largest hot alphabet and loses badly on the repeated
  blocks. Choosing the smallest image after building all alternatives
  is a retrospective size comparison. These generated cases cannot
  validate a selector on new data.

## Evidence and reproduction

The [aligned](../../bench/results/vldb-directory/aligned.tsv),
[packed](../../bench/results/vldb-directory/packed.tsv),
[mixed](../../bench/results/vldb-directory/mixed.tsv) and
[bitmap](../../bench/results/vldb-directory/bitmap.tsv) ledgers retain
all 96, 96, 15 and 15 images respectively as sizes, component counts,
input and image digests. Each script serializes and reopens the
[ordered list codec](directory_shifts.py) or a
[specialized control](directory_specialized.py) and compares every
rank against its original input. The inputs comprise 15 generated
profiles. Reusing them over 222 images yields 29,097,984 checked
lookups. These are repeated checks of the same inputs.

Run `python3 -B -m docs.vldb.navigation` for the fast audit. It
checks 4,095 rotation bounds, 3,052 balanced obstructions where a
positive prefix is necessary, 46 small alignment variants and ten
specialized variants. The [ledger check](directory_ledger.py) verifies
fixture identity, component sizes, coverage counts, the table and
packing invariance. It does not re-encode every image. The
[full replay](directory_shifts_check.py) below reconstructs all raw
rows including image digests from the same deterministic generators.
Use Python 3.11 or later with the standard library. Run from the
repository root with pipeline failure checks enabled.

```sh
set -eo pipefail
r=bench/results/vldb-directory
python3 -B -m docs.vldb.directory_shifts_check --blocks 2048 | cmp - "$r/aligned.tsv"
python3 -B -m docs.vldb.directory_shifts_check --blocks 2048 --packed | cmp - "$r/packed.tsv"
python3 -B -m docs.vldb.directory_shifts_check --blocks 2048 --specialized mixed | cmp - "$r/mixed.tsv"
python3 -B -m docs.vldb.directory_shifts_check --blocks 2048 --specialized bitmap | cmp - "$r/bitmap.tsv"
python3 -B -m docs.vldb.directory_ledger
```
