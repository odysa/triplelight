# Independent verification of TLRECT01 and TLRECT02

This packet checks a raw sorted RDF triple stream against one factored
image. It uses Python's standard library. It does not import the Rust
builder, its scan implementation, or any expected result produced by
either of them. The old TLRECT01-only packet remains intact. Its
manifest SHA-256 is
`9d62e20866612d2b003d4bf0bb0199b6893c6017ee55171c569223c04f039dde`.

## Usage

From the packet directory, run the synthetic checks with Python 3.12
or 3.14. The script also accepts a specific interpreter through
`PYTHON`.

```sh
PYTHON=python3.12 sh verify.sh
python3.12 -IBS -Werror verify.py input.raw image.idx
python3.12 -IBS -Werror verify.py input.raw image.idx --scans exported
python3.12 -IBS -Werror verify.py input.raw image.idx --digests hashes.json
python3.12 -IBS -Werror verify.py input.raw image.idx --cover-only
```

Keep all inputs immutable during verification. Success writes one
JSON report to standard output. Invalid input exits nonzero. Timings
for these commands are validation costs and must stay outside engine
timings.

* `input.raw` contains strictly increasing, unique SPO records. Each is a
  headerless little-endian triple of unsigned 64-bit IDs.
* `--scans` requires six binary files named `SPO.bin`, `SOP.bin`,
  `PSO.bin`, `POS.bin`, `OSP.bin` and `OPS.bin`. Lowercase names
  also work. The fields must be in **physical order**. For example,
  `POS.bin` stores each row as three little-endian words in the order
  predicate, object, subject. Every record, the order and the exact
  file length must agree.
* `--digests` accepts a JSON object mapping exactly those six uppercase
  order names without extensions to lowercase SHA-256 digests of the
  corresponding physical bytes. Duplicate keys fail validation. The
  option can accompany `--scans`. A supplied hash is a weaker check
  than comparing every external record directly.
* Without external input the six digests are reference answers only.
  The fields `scan_bytes_checked` and `supplied_hashes_checked` distinguish
  the three kinds of evidence.
* Up to 100,000 rows, the verifier additionally sorts direct field
  permutations of the source and checks every reconstructed order.
  Beyond this threshold, or with `--stream`, it verifies the complete
  source in SPO order and produces all six reference scans by merging
  decoded membership lists. It checks strict ordering and counts at
  every output. It does not retain a copy of the expanded graph in
  this mode. The report records whether the extra independent sort ran.
* `--cover-only` checks all structural and source constraints. It only
  computes the SPO hash and cannot be combined with external order
  checks. Use this when a six-order scan would be too expensive.

## Image contract

All metadata words and payload words are little-endian unsigned
64-bit integers. The eight literal bytes `TLRECT01` or `TLRECT02` precede the
predicate count and total number of triples. Predicate sections are
strictly increasing by predicate ID. Each records the predicate, row
count, positive group count and mode in that order. An empty graph
has no sections.

For each label i, section p represents all combinations of a subject in
S(i) and an object in O(i) at predicate p. Both sets must be nonempty.

| Mode | Partitioned side | Constraint |
|---|---|---|
| 0 | Subject | One subject per label |
| 1 | Subject | The object lists of different labels must be distinct |
| 2 | Object | The subject lists of different labels must be distinct |
| 3 | Object | One object per label |

Labels are dense and start at zero. The label assignment itself is
arbitrary. `sections_numbered_by_first_anchor` counts the sections
numbered by the first term of each partition group. The count has no
effect on acceptance.

Subjects come first, then objects. Each side has four columns.

1. A term for every membership in strict (term, label) order.
2. The label corresponding to each such term.
3. One cumulative exclusive end per label in label-major order.
4. Indices into the first two columns yielding strict (label, term)
   order. This column is empty exactly when the labels of the second
   column are already nondecreasing.

## Column encoding

Every column starts with three words (n, arg, code). Only n values
are decoded. Empty columns must use three zero words. No computation
may wrap a 64-bit value. The verifier accepts legal encodings even
when another legal representation would be smaller.

| Code | Versions | Interpretation |
| --- | --- | --- |
| 0 through 64 | 01, 02 | arg is the minimum. The code is the packed residual width. |
| 65 | 02 | n ≥ 2. Value i equals arg + i. There is no body. |
| 134 through 138 | 02 | n > 0. arg counts payload words, excluding the page directory. |

Other codes fail. A plain packed body stores each delta from its base
starting at bit i × width, least significant bit first. It occupies
ceil(n × width / 64) little-endian words. A constant body has zero
width. Unused high bits in a final word must be zero.

For a paged column let B = 2^(code − 128). The column starts with
ceil(n/B) directory entries. Each contains the two words base and
meta. All page bodies follow the entire directory. The high 56 bits
of meta are the page's word offset relative to the first payload word.
Bit 7 is a slope of zero or one and the low seven bits are a width
from zero to 64. The offset must equal the number of payload words
used by all prior pages. Empty payloads may therefore share offsets.
The final cumulative word count must equal arg exactly.

Each page restarts on a word boundary. Its first value has local
index j = 0, including on a short final page. At global index i
the value is base + slope × (i mod B) + delta. The decoder checks
that the minimum delta in each body is zero and that its width is the
bit length of the largest delta. The OR of all deltas has this same
bit length. Nonzero padding, truncation, offset gaps, overlapping
payload words, integer overflow and unconsumed trailing bytes fail.
The sequential bit reader extracts blocks of up to 64 values at a
time. Random access gathers one or two adjacent words instead.

## Why this certifies the source

The decoder checks both term and label orders. Within a label every
selected term must strictly increase, so an index cannot be reused
there. One index cannot serve two labels because the associated label
must match. Exactly as many positions are selected as there are
memberships, proving a bijection without a visited bitmap. In grouped
modes a digest only narrows possible equal neighborhoods. A hit
requires exact comparison of every member before rejecting two lists
as equal.

On the partitioned side each term occurs at most once. Thus no two
rectangles at a predicate can share a triple. Predicates distinguish
the remaining sections. Each section's declared count must equal the
sum of its rectangle areas, and their total must equal the raw record
count. The validator also compares the complete SPO stream exactly
against the source and requires strict increase. This catches
missing terms and reordered or duplicated source rows even when the
structural counts agree.

For a fixed predicate, a term on one side identifies one or more
labels. Its complete neighbor list is the ordered merge of the opposite
members of exactly those labels. The lists are disjoint when there are
multiple labels, since the other side must then be the partition.
This gives an ordered pair stream per predicate. Concatenation in
predicate order yields PSO and POS. Merging the streams with the
predicate inserted in its required key position yields the other four
orders.

## Single-pass source check

In `--cover-only` mode the verifier reads 8,192 records per block,
updates the source digest over these bytes, and groups the decoded
stream by (subject, predicate) across block boundaries. These pairs
must strictly increase. Each predicate owns a forward cursor over
its subjects. Looking up a source prefix advances just that cursor
and must yield precisely the observed subject. Every expected object
is compared against the corresponding source object with exact length
and strict ordering checks. No cursor may have an unvisited subject
at EOF. Fixed-width little-endian unsigned fields have a unique
encoding, so this check is equivalent to a complete byte comparison.

This path avoids constructing a merge heap across predicates and
avoids repacking each triple for hashing. In a subject run with more
than one label, each object belongs to just one partition label.
If that partition is already in term order, label lists concatenate.
If the run covers every label, the object column itself suffices.
For other large runs with over 256 labels the checker gathers object
ordinals by sparse blocks of 1,024 bits. It sorts the touched block
numbers, then enumerates set bits in order. Each ordinal occurs at
most once by the partition and inverse checks. This avoids scanning
the complete object side for each high-fanout prefix.

The masks are live for a single prefix, with at most
ceil(number of object memberships in this predicate / 1024) dictionary
entries. At eight million memberships that is at most 7,813 entries.
This is a bound on that directory alone. The checker does not retain
the expanded relation. No eight-million-row run, performance measurement
or peak-memory claim accompanies this packet.

## Resource limits and scope

The image is mapped read-only. The structural checks retain a digest
directory only for groups sharing one first term. The full six-order enumerator
retains predicate cursors and at most 256 neighbor iterators per
active predicate. Above that fanout it scans the opposite anchor terms
and checks membership by binary search. This can repeat work on
high-degree data. It is an audit strategy, with no claim of efficient
query evaluation.

The `section_bytes` fields partition image bytes. Headers include
all fixed column headers. The remaining buckets include page
directories and final-word padding. The `role_bytes` ledger
partitions the same image by function.
Its headers include only the global and predicate records. Incidence
charges the term and label columns including metadata. Navigation
charges the label ends and inverse columns including metadata. Each
ledger alone sums to `image_bytes`. The `padding_bits_in_payload`
count and `page_directory_bytes` are descriptive. Both are already
charged in the byte totals. The report excludes any dictionary,
manifest, side files, working memory or temporary files outside this
single image. Validation concerns the ID relation. A successful
check supplies no claim about SPARQL bags, join counts or runtime
operator selection.

## Checks exercised

The 25 tests run on CPython 3.12.12 and 3.14.3 using synthetic data.
For each version they cover all 512 binary 3-by-3 relations, four
orientations, two numbering conventions and six orders. The 4,096
TLRECT02 variants also undergo source-driven coverage. Further checks
include every page shift, both slopes, widths 0 through 64, short
final pages, legal repeated offsets, extreme IDs and deliberately
malformed encodings. A constant test signature forces the exact
neighborhood comparison path.

Other tests cover 24 deterministic mixed graphs, interleaved
predicates, sparse high-fanout groups, a source prefix spanning
multiple blocks, and a 317-by-317 Cartesian product above the sorting
threshold. The six exported test orders are manufactured directly
from raw triples. Reordered, truncated or missing scans, invalid
source records and incorrect digests must fail. The fixture encoder
packs each entire body as a single integer independently of both
decoding paths.

A separate 1,515-record command-line smoke test used five predicates
and all three encoding families. It agreed in six-scan plus digest,
streamed and coverage-only modes. Removing the final byte of the
image produced a truncation error. No Rust binaries, external datasets,
or engine benchmark runs were involved.
