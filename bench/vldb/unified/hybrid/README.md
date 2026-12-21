# G · Ordered access to exact role classes

The question is whether one can both factor away dense rectangles and
seek directly to the next RDF term, even when aliases of different classes
interleave. G combines the single [succinct relation](../../../../docs/unified-succinct.md)
with exact neighborhood classes. [Shared stars](../../../../docs/unified-radical.md)
also expose this type of sharing. Wavelet matrices, quotient graphs,
lower bounds and heap merges have prior art. We test an ordered access rule
on a particular combination of them. This experimental reader has no
production format or default dispatch.

```mermaid
flowchart LR
  subgraph Before
    A[Sorted RDF triples] --> D[Succinct relation] --> Q[Six logical orders]
  end
  subgraph After
    B[Same triples] --> C[Exact tagged neighborhoods]
    C --> H[Minimum S and O representatives] --> R[One reduced relation]
    C --> M[Ordered alias maps]
    R --> P[Core prefix and successor]
    M --> G[Repair alias gap or merge terminal intervals]
    P --> G --> O[Original ordered RDF IDs]
    M --> W[Multiplicity per class]
    P --> W --> F[Weighted intersection count]
  end
```

## Representation and losslessness

Let $N$ be the number of distinct triples in the snapshot.
Two subjects share a class exactly when their ordered sets of original
$(p,o)$ are equal. Objects use $(p,s)$ in the opposite direction. In the
joint variant both tests must hold on the same term, with explicit
direction tags. Store only nonidentity mappings to the least term of
each class. Predicate IDs never change. A term absent from a directory
maps to itself. Equality uses every original ID, independently of any
hash. Duplicate rows collapse before comparison.

Write $s'$ and $o'$ for the two minima. If $(s,p,o)$ exists then replacing
$s$ by $s'$ preserves it, and replacing $o$ by $o'$ in that resulting triple
also preserves it. The replacements are reversible, so the fiber of any
retained triple is a complete rectangle. Keeping just the triples whose
two endpoint IDs are already minima suffices. The distinct rectangles
partition the input. Thus $\sum_{(s',p,o')}|S(s')||O(o')|=N$. These weights
count RDF triples. Query projection can repeat the same term several
times, and its multiplicity must be accounted for separately.

The core stores $q\le N$ triples. In each directory, $a$ ascending
non-minima map to $h$ ascending distinct owners through one stable wavelet
matrix over $a$ owner codes. Only classes of size above one require an
owner entry. The space model is the serialized D image on $q$, plus
the cost of two alphabets and approximately
$a\lceil\log_2 h\rceil$ bits per directory, with samples, word padding
and headers. Constant code alphabets can skip the levels. The joint
variant needs just one map but can leave more core triples. The actual
byte contract uses the encoder for every component including the
outer length and framing. Count the manifest and term dictionary
separately whenever reporting total bytes per triple.

`TL_SUCCINCT_CUTS=span` also prices closing as many as 256 large unused
gaps in an alphabet. Each winning cut retains the dense right boundary
and the cumulative undo shift. The trial prices prefixes of gaps in
decreasing length, including undo words. This is a restricted local
search. It does not minimize whole-image cost. Test D with and without
cuts as a separate control.

## Restoring order

Mapping the fixed prefix through the relevant directories is exact.
For zero lower bound the minimum remaining tuple is the core minimum,
because mapping any qualifying tuple back to its representatives can
only lower its unfixed coordinates. Restore the fixed IDs literally.
For a predicate bound the same argument applies without translating
the bound. For an unfixed endpoint with bound $l$, mapping $l$ itself
to its owner would be incorrect.

Let $h$ be the first admissible core coordinate at or above $l$,
or an open upper bound if none exists. An earlier answer must have
coordinate $x\in[l,h)$ with owner below $l$. Otherwise its owner
would be an earlier admissible core coordinate. The remaining suffix
for $x$ is minimized by the first matching core suffix of its owner.
There are two exhaustive ways to find the missing candidate.

* Scan ascending aliases in the gap. Check their owners against the
  fixed prefix. The first match wins.
* Visit core rows below $l$ in order. For each distinct owner, inspect
  its stable terminal interval for the first member in the gap.
  Keep the smallest candidate. Only the first suffix per owner can win.

`bounded` first tries at most $4+\lfloor q_P/4\rfloor$ aliases,
where $q_P$ counts core rows at this prefix. It skips the count for
gaps of size at most four. Continue with the owner procedure from
the first untested alias if needed. This avoids materializing the
expanded prefix. The threshold is a heuristic, without a competitive
time guarantee. For $g$ gap entries and $r$ matching rows below the
lower bound, the forced scans can cost $g$ core probes or a traversal
of $r$ rows plus interval lookups. The bounded variant can pay for
both a prefix of the former and all of the latter.

For an unconstrained first coordinate, merge the core alphabet with
the disjoint alias alphabet. A joint alias can be inactive in one
direction, which requires a membership probe. For two fixed columns,
heap-merge each successive core minimum with the unseen tails of earlier
classes. Space is linear in the number of open intervals. Emitting $k$
members with at most $b$ intervals uses $O(k\log(2+b))$ heap work plus
the cost of core navigation, maps and inverse selects. Internal
transposition by D still counts. A broader range can expand and sort
a whole prefix. The benchmark records those positions and any
reconstruction work. No constant-delay claim applies.

## Folds, construction and limits

For two independent lists with the same tail partition, intersect the
owners and add the class cardinality for each match. The joint option
also permits this across S and O tails. Different independent partitions
require a join on original IDs. In the triangle count the first
intermediate can be multiplied by class size only for joint classes.
In the other variant transfer each actual intermediate to its
outgoing role. This condition prevents introducing nonexistent paths.

The prototype constructs complete tagged incidences in memory,
sorts them into groups and compares whole signatures within equal
lengths. The role variant makes separate passes. The joint variant
can stage $2N$ incidences. Ordering length buckets and comparing equal
length lists costs $O(N\log N)$ comparisons of constant-size incidence
records in total. Filtering an SPO stream by sorted alias membership
costs $O(N\log(2+a_O))$ after the maps are built. The worst-case
workspace is linear in the input, before D construction. No external
build bound is claimed. A highly regular class can shrink the core
while increasing scratch, tail seeks and reconstruction time.

## Running the checks

From the repository root, run the isolated contract checks and compile
the trial driver. Use a new output directory for every run.

```sh
bash bench/vldb/unified/hybrid/check.sh
cd bench/vldb/unified/trial
export CARGO_TARGET_DIR="$PWD/target"
cargo build --locked --release --features fiber
python3 -B matrix.py "$CARGO_TARGET_DIR/release/relation-trial" \
  "$SOURCE" "$PACKET" "$OUTPUT" --starts 2 \
  --arms D D-span G-role G-joint G-role-fold G-joint-fold \
    G-role-span G-joint-span G-role-span-both G-joint-span-both \
    G-role-span-aliases G-role-span-owners G-role-span-bounded \
    G-joint-span-bounded
```

Follow the [trial protocol](../trial/README.md) to produce the SPO dump,
independent question packet and SPARQL snapshots. The environment flags
apply only to these experimental builds. Freeze a separate output even
for a failed start. Preserve input ordering, dictionary and binary
identity. Cache state defaults to unknown. Preparing the SPO dump,
assigning term IDs and generating dictionaries are outside this
construction interval.

The independently measured source tips are `16f2e5dc` for exact
classes, `ac81ab53` for cuts, `a1f47d12` for minimum seeks and
root streams, and `1b206cca` for gap repair. These historical
branches preserve failed hypotheses as well as the current policies.
The release integrates them on the shared trial interface.
