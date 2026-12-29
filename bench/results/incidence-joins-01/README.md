# One incidence index for six RDF orders and two kinds of joins

A predicate can have millions of edges and just thousands of distinct
objects. Copying the predicate into several indexes repeats endpoint
information. A second cost appears when a join turns two neighborhoods
into a product and a downstream operator asks for a count or a short
page. This experiment keeps the neighborhoods intact across that
boundary. A scan, a grouped product and a cyclic join share one image.

This is an opt-in ID-level prototype with a separate executable. It
uses the IDs of a fixed dictionary. It does not implement term encoding,
SPARQL planning, HTTP, update visibility or persistence across snapshots.
Index byte counts exclude the external dictionary. The implementation
and all checks are independent of the default query path.

```mermaid
flowchart TD
  I[Unique sorted SPO input] --> G[Group by predicate and anchor]
  G --> S[Subject to group incidences]
  G --> O[Object to group incidences]
  S --> R[Ordered group access]
  O --> R
  R --> F[Six ordered scans]
  R --> P[Match centers and multiply degrees]
  P --> C[Count]
  P --> V[Page by product rank]
  R --> M[Measure local overlaps]
  M --> T[Weighted triangle]
  M --> K[Keep one term and count a four-cycle]
```

## Run the checks

Use a 64-bit host, Rust 1.100.0 and CPython 3.12 or 3.14. The executable
uses only the standard library. Set `PYTHON` if needed. Run the following
from this directory.

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.12 bash verify.sh --full
```

The short check compiles both Rust programs, runs their unit and
integration checks, validates the recorded census, and regenerates
three cases under all five layouts. The full check rebuilds the entire
[census](expected.json.gz). The same audit can keep every process
receipt on disk. Set `work` to a new, writable directory.

```sh
mkdir "$work"
rustc --edition=2024 -Dwarnings -Copt-level=3 -Coverflow-checks=on \
    src/main.rs -o "$work/rect"
python3.12 -IBS -Werror audit/check.py "$work/rect" reader graphs "$work/run"
gzip -dc expected.json.gz | cmp - "$work/run/result.json"
```

The [audit](audit/check.py) checks 21 small graphs and eight
[degree-matched families](audit/degree.py) at three sizes. It compares
all 225 images to independent input, checks all six scan streams, counts
directed triangles from ground truth and verifies bounded bag exports
row by row after sorting, including rejection below the required cap.
[Replay](replay.py) checks eight scheduling modes per image.
See [generation controls](graphs/README.md), the [independent image
reader](reader/README.md) and a [standalone scan comparator](six/README.md).
The last one sorts the raw tuples independently in numeric order. An
image fingerprint alone cannot establish query correctness.

## What is stored

For a fixed predicate, put anchors with identical complete
neighborhoods in one class. Each class is a product of two nonempty
sets. The anchor side partitions its domain. Distinct products are
therefore disjoint even when their opposite sides overlap. An edge
belongs to exactly one product. Equality compares the entire ordered
neighborhood after a hash-table lookup. Group IDs are local to a
predicate.

| Layout | Anchor | Grouping |
| --- | --- | --- |
| `stars` | subject | one subject per group |
| `dual-stars` | object | one object per group |
| `forward` | subject | equal object lists |
| `reverse` | object | equal subject lists |
| `smallest` | per predicate | minimum exact encoded byte size of the four candidates |

The last option pays for all candidates. Ties use the mode order
`stars`, `forward`, `reverse`, `dual-stars`. For reproducibility,
`pick-211` chooses modes by these zero-based ordinals for three
predicates in ascending ID order. The [aligned builder](src/aligned.rs)
is used for explicit `build dual-stars` only. Filtering a strict SPO input on P
already leaves subjects in order and their objects sorted within each
subject. Rank objects once and scatter stable group positions into
32-bit slots. There is no need to sort two arrays of pairs. IDs wider
than 32 bits use a per-predicate fallback with the same wire format.

## Navigating the image

Input consists of strictly increasing, unique SPO triples as three
little-endian unsigned 64-bit integers per record. TLRECT02 has a
24-byte prologue followed by one 32-byte header per predicate. Each
side has four columns. Keys and labels are ordered by (term, label).
Cumulative ends and, when needed, a permutation of slot numbers give
access in (label, term) order. A monotone label stream needs no
permutation. Count all columns, including reverse navigation, when
reporting storage. The image has two logical access directions.
It still duplicates some ordering information.

`plain` stores a common base and bit width per column. `unit` can also
represent consecutive integers without a payload. `page-6` through
`page-10` allow aligned pages of 64 through 1,024 symbols. A page
encodes residuals from a local base with slope zero or one. The
`auto` policy compares encoded word counts including page directories
and padding. It combines statistics of adjacent 64-slot chunks and
writes only the winning representation.

For each scan choose the side whose variable occurs first after
ignoring the predicate. An incidence selects an ordered list on the
other side. Merge these disjoint streams within a key. If P comes
last, merge across predicate streams too. Exact seeks compare decoded
fields in place. No seventh table of emitted rows is stored. Very wide
keys and missing prefix constraints can still require many live cursors.

```sh
python3.12 -IBS -Werror graphs/rect.py make parity toy "$work/input"
read -r p q r < "$work/input/predicates.txt"
src="$work/input/triples.le"
img="$work/r.idx"
bin="$work/rect"
"$bin" build smallest "$src" "$img" auto
"$bin" check "$img"
"$bin" scan "$img" SPO "$work/scan.bin"
cmp "$src" "$work/scan.bin"
"$bin" scan "$img" POS - "$p"
```

Scan output columns follow the requested order. A dash checks the
order and discards output. Prefix arguments follow the physical order.

## Pages of a two-edge join

For distinct variable names and fixed P,Q, a center c contributes
the product of its two neighborhoods. Equal predicate IDs are legal.
A star on a repeated predicate includes the diagonal. The supported
patterns are `in_star` (left P c, right Q c), `out_star` (c P left,
c Q right), and `path` (left P c, c Q right).

`scan` and `jump` return the sum of the products of the two degrees.
The latter can skip stretches of unequal keys. `view` also records
cumulative mass and two index ranges per matched center. For a requested
rank, binary search finds a center. Divide its residual offset by the
right degree. Quotient and remainder are the two leaf ranks. The
reader can select directly from single lists. Interleaved groups
at one center may require a local sort. No earlier product is visited
to reach this offset once the directory has been built.

```sh
mkdir "$work/pages"
"$bin" pair "$img" in_star "$p" "$p" jump 4
"$bin" pair "$img" in_star "$p" "$p" cert "$work/answer"
"$bin" pair "$img" in_star "$p" "$p" pages "$work/pages" 7 0 3
python3.12 -IBS -Werror pair/verify.py --spo "$src" --cert "$work/answer" \
    --shape in_star --predicates "$p" "$p" --slice 3 7 --rows "$work/pages/1.le"
```

Result rows contain (left, center, right) in numeric (center, left,
right) order. This is a local ordinal order. It has no implication
for SPARQL term ordering. Each certificate record has a four-word
header (center, left length, right length, zero), followed by both
lists. The [checker](pair/verify.py) derives the matched centers and
both lists independently from SPO. An answer certificate, an exact
count, a bounded page and a complete SELECT response have different
output costs. Charge the directory, scratch, materialization and
wire bytes at their actual boundaries.

## A cycle with mixed directions

Consider `?x P ?y . ?y Q ?z . ?z R ?x`. With one label per atom,
the three variables have independent choices from the intersections
of their two incident member lists. Weight a pair of labels by this
intersection size. The sum of the products of the three weights is
the answer. Every original edge has a unique label, so every full
binding contributes once.

`count flat` works on raw edges. `factor` works on three weighted
overlap matrices. `split` tries to remove a nonnegative outer product
from each matrix. Normalize the coordinatewise minimum of the full
rows by their gcd, then subtract the largest integer multiple that
fits each row. For a rank-one term the cyclic trace becomes a path
sum. Earlier matrices use their residuals, so terms never overlap.
`either` tries the transpose if a full row is unavailable. None of
these rules guarantees low residual cost on irregular supports.

Eliminating every variable can be a poor choice. In the parity case
the smallest image mixes directions, saving eight bytes. One shared
variable has fanout on both sides. The three-overlap plan rejects the query
before forming an oversized product. The implementation caps the
work for **each** variable by the sum of its two membership counts.
This policy can reject even when the global budget in the proof would
suffice. For example, with three edges into a center, three out and
one closing edge, `pick-030` needs nine products against a local
budget of six at the center, but only eleven against fourteen globally.
A different contraction on the
same image recovers all eight answers.

```sh
"$bin" count flat "$src" "$p" "$q" "$r" 1
"$bin" ring "$img" "$p" "$q" "$r" local auto 1
"$bin" ring "$img" "$p" "$q" "$r" fast-4 auto 1 8 "$work/solutions"
```

Keep one variable as two incidence lists and eliminate the other two.
Each atom has a functional anchor. At most one of the three variables
can have two nonfunctional sides. Keeping that variable makes every
other product linear in the incident memberships. Measure all three
candidate volumes before allocating label products. The smallest
volume is bounded by total input memberships, counting each atom role.
After coalescing, the support is a weighted, typed four-cycle problem.

An arrow on each support edge selects the work to retain. Discard a
two-edge extension exactly when both arrows point away from the middle
vertex. Use the [ownership rule and directed-cycle correction](orientation/PROOF.md)
to count every weighted cycle once. `local` charges each edge the
smaller opposite degree. Its retained work is at most twice optimal.
`near-h` uses at most 2h² projected steps. `fast-h` uses at most
3h+1 smoothed steps with an integer grid. Both check a lower bound
before reporting a 1+1/h guarantee. Use a positive integer in place
of h. Both modes accept h up to 64.

The guarantees cover retained wedges on the **same coalesced support**.
They exclude pivot selection, data access, scheduling, cache behavior
and answer export. A smaller wedge count can cost more time. These
bounds do not establish a new general covering theorem. See the
[exact small oracle and separation examples](orientation/EXAMPLES.md),
[projection analysis](refinement/PROJECTED.md), [accelerated proof](refinement/PROOF.md)
and [prior work and scope](refinement/README.md).

## Resource and failure boundaries

- `--limits ROWS BYTES CELLS` before the command sets logical admission.
  Defaults are 128,000,000 rows, 2 GiB of encoded image and 12,000,000
  operator cells. The representation uses 32-bit row positions and
  permits up to a million predicates. The candidate builds the encoded
  columns to obtain the exact size. It checks the byte limit **before**
  allocating the contiguous output buffer.
- The row bound is checked before expensive semantic validation. A
  short affine column can describe a very large relation. The reader
  verifies the strict incidence order, functional anchors, exact
  cardinality, group boundaries and stable inverse. A bounded temporary
  permutation allows sequential checking on suitable shapes. Otherwise
  the reader checks positions against the image. These checks guarantee
  the declared partition and scan semantics. The `check` command also
  verifies that `forward` and `reverse` coalesce equal neighborhoods.
  Among groups starting with the same key it sorts ranges by length
  and exact member sequence. Their maximum simultaneous count is
  subject to the cell limit. The independent reader checks this
  grouping rule on every admission.
- Cell limits apply to individual structures or logical product volumes.
  RSS can exceed this budget. Hash maps, vectors, decoder buffers, witness
  lists, and simultaneous structures require additional memory. Report
  operating-system high water marks separately. Use OS limits for
  resource isolation. The test executable reads a whole index into RAM.
- A page is limited to 65,536 rows. Exports reject insufficient row
  budgets. A complete file is flushed and published by a no-clobber
  hard link in the same directory. Each page file commits independently. Interruptions can leave staging files.
- Test only immutable inputs and fresh outputs on a local filesystem.
  An image encodes no dictionary identity. Bind inputs and outputs to
  an external manifest. The standalone code carries no claim about
  recovery, malicious inputs, arbitrary SPARQL semantics or end-to-end
  engine performance.
