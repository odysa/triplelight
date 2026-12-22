# Native all-point migration and six strict replays

This is a separate executable for the all-point, Sweep variant of the
[staircase image](staircase.md). It consumes two ordered projections of
one immutable relation with a shared term dictionary. The triple incidence
is encoded by a slot permutation and two sets of group starts. The label
dictionary, its OP order and sampled cycle predecessors remain explicit
costs. No star cap, path optimizer or census pass is needed. The
[guarded grammar worker](catalog_wire.md) keeps its own image and replay
contract.

```text
Before   SPO slice → sort labels, build cells → sort slots → point image
         point image + copy → ordinary validator → general range visitors

Now      SPO → IDs, bucket starts and ends ┐
         POS → PO catalog / object stream ├→ packed posting-to-local slots
                      └→ OP heap merge    │    + group starts, cycle links
                             private bounded file
                                       ↓
             streamed columns → cycle walk → direct order proof
                                       ↓
         sequential groups | OP traversal | bounded merge
                                       ↓
                     exact trusted key-by-key comparison
```

## Build and replay pack

Run from `bench/vldb/unified/radical` with the sibling `contract.rs`
available. Compile once per target. The marked build counts nominal
packed bytes at open, including validators and repeated probes. Omit
the feature for a lean build without this field. Both versions report
nominal scan bytes. Neither count represents elapsed time or OS I/O.

```sh
set -eu
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --cfg 'feature="footprint"' study/points.rs -o "$OUT/points"
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --cfg 'feature="footprint"' --cfg 'feature="stair-frontier"' \
  --test study/points.rs -o "$OUT/points-tests"
"$OUT/points-tests" --test-threads=1
python3 -B study/fixtures/native_points.py "$OUT/points"
```

Below are example static limits for 1,253,567,798 rows. Supply a fresh
private `NEW` path, actual vector and disk allowances, and a trusted
producer for each available order. The example provides 23 GiB to the
vector model. Apply a separate process limit and retain headroom for
producer processes, allocator and OS. Use `plan` before acquiring either
source. The template assumes the producer command takes the named
order and store path and emits native field order.

```bash
set -euo pipefail
worker="$OUT/points"
n=1253567798
s=92498623
p=8604
v=24696061952
d=21750296393
"$worker" plan "$n" "$s" "$p"
"$worker" native "$SPO" "$POS" "$NEW" "$n" "$s" "$p" "$v" "$d"
"$worker" gate "$NEW" "$n" "$s" "$p" "$v"
"$worker" open "$NEW" "$n" "$s" "$p" "$v"
for order in spo pos ops sop osp pso
do
    "$FEED" "$order" "$BASE" |
        "$worker" "native-$order" "$NEW" "$n" "$s" "$p" "$v" -
done
```

The writer accepts existing read-only input files or two named pipes.
For pipes start both writers concurrently before either finishes.
The consumer opens SPO, then POS, drains SPO completely and then drains
POS. A blocked POS writer must not hold a lock required by the SPO
writer. Close inherited descriptors, supervise all statuses including
producers, terminate stranded writers on failure and preserve every
failure record. A private partial output may remain. The executable
uses exclusive creation and `sync_data`, with no publication or rename.
A single `-` denotes stdin. Each fresh pass needs its own source.

All records are headerless triples of little-endian u64 values. The
first input is [S,P,O]. The second is [P,O,S] for `native` or [S,P,O]
in POS order for `pair`. Either input can have adjacent duplicates at
construction. At replay, `native-xyz` takes fields in XYZ order and
`xyz` takes [S,P,O] sorted by XYZ. Comparisons require distinct, strict
records. A duplicate-bearing construction source needs a separate
distinct replay producer. Missing, excess, truncated or different
records fail. Report unsupported orders explicitly if the producer
lacks an order. Account for any external sorting and temporary space.
Direct file comparisons use the same final argument in place of `-`.

The writer preflights both allowances before creating the file or
opening feeds. A successful `gate` checks only length and opening
allowance. It reports `open_vectors` and one `*_vectors` charge per
order. Each replay independently checks its own charge, fully opens
and structurally validates the image, then compares every row. The
separate `open` measures this first part in isolation. Require zero
process statuses, `verified=1`, and `distinct` equal to the trusted
count. Report `check_reads` and `reads` separately for startup and scan.
`sorted` and `buffered` count heap submissions including reinsertions.
They exclude comparisons and emitted rows, which use no output vector.

## What the two inputs prove

The SPO pass records each sorted subject, its contiguous local bucket,
global P and O extrema, and the distinct total. The POS pass consumes
one free slot at a time in its subject's bucket and emits its ordinal
into the direct permutation. It validates posting order, ranks, limits,
bounds, per-bucket capacity, final bucket exhaustion and the same global
extrema. Each PO change starts a posting and contributes a label. Each
P change adds a run. The [guarded catalog](catalog_wire.md) is chosen
from the actual runs. Objects are packed directly into the private file,
moved backwards into their final position, then merged within the file
to produce the OP-to-PO permutation.

On coherent inputs the POS subsequence for a subject is exactly its
SPO suffix order. Hence the next slot is the local rank of that edge.
Every slot is assigned once and every label's posting has strictly
increasing subject rank. The two start sets are sufficient because
every represented coordinate is live. The [descent and unit-rise
checks](slot-order.md) verify both strict projections with one direct
scan. The independent cycle walk validates the inverse directory before
the order scan. They use a single visited bit per slot in disjoint
phases. The validator checks both label orders, all dimensions,
structural directories, full point coverage and end of file. It accepts
the empty graph with a positive plan.

Counts and geometry cannot prove equality of the original feeds. For
example, take SPO from {(0,0,0),(1,0,1)} and POS from
{(0,0,1),(1,0,0)}. These inputs pass the dimension and support checks.
The file encodes the latter relation. A POS comparison against the
second input would also pass. **Verify against a fresh, trusted SPO
feed before accepting the migration.** A changed source or a producer
which consistently supplies the wrong graph is outside this guarantee.

## Resource model

Let N, S, P be positive upper bounds on distinct triples, subjects and
predicates with S,P ≤ N ≤ 2³²−1 on a 64-bit target. All RDF IDs,
including zero and MAX, remain legal. The local rank and its exclusive
bucket end fit u32. Put A(m,x) = 8 ceil(m bit_length(x)/64), with
bit_length(0) = 0. Define the following byte charges.

```text
W = ceil(N/64)                          J = floor(2N/17)
L = A(N,N−1)
H = 8W + A(W,J) + A(J,N−1)
G = 2 (8W + A(W+1,N))
K = min(17 + 8N, 51 + 8P + A(P+1,N) + A(ceil(N/512),2P−1))
I = 16 + 30·17 + 8S + K + 8N + 2L + H + G
V = 24S + 12 ceil(S/4) + 32W + 8J + L + H + G + 16640P + K + 16 MiB
```

The image ceiling I includes the signature and count, up to 30
non-predicate column headers, the subject column, the guarded predicate
bound, objects, OP permutation, direct slot permutation, cycle support
and both group directories. Of the headers, three are subject, O and
OP, nineteen belong to the empty Sweep representation, four cover the
route and cycle support, and up to four are starts and rank prefixes.
The two full live sets need only flags. Each cycle of length k greater
than 16 contributes ceil(k/16) ≤ 2k/17 marks. The other cycles have no
marks. This proves the bound J on predecessor entries. All PO label
counts are at most N. Guarded flat never costs more than the sampled
option when selected. A selected cut table also fits its sampled
envelope. These facts justify the minimum defining K.

Every file write checks its position and end against I. The initial O
stream and backward relocation stay inside its final extent. If the
final image has F bytes and the packed O data has T bytes, total logical
file writes are F+T, relocation reads T and the OP merge reads between
T and T+8(P−1) bytes, since only boundary words can be shared by runs.
There is no second temporary file. Charge 24 bytes per raw input record,
including duplicates. Each full replay additionally reads the image
and an entire trusted feed. A full six-order comparison with no duplicate
records therefore transfers 192 bytes per triple in feeds alone,
including the two build feeds. The plan bounds logical file length.
Blocks, retained snapshots, asynchronous writes and external producers
need separate allowances.

The requested vector ceiling V adds both raw and packed subject IDs and
two u32 cursors, a dense rank table of at most sixteen membership bits
and eight rank bits per subject with word rounding, unpacked directory
or cycle workspace, raw predecessor entries, packed direct route and
directories, run and heap state, and the chosen predicate table. Dense
ranks are used only for small enough ID spans. Sparse IDs use binary
search. During group construction the two raw starts and one raw
prefix need at most 24W+8 bytes. Raw visited and marked words, then
raw marked words and prefixes, need at most 16W during the later cycle
stage. The allowance of 32W plus the fixed reserve covers both stages.
No full inverse is built. Per predicate allow 16,384 merge buffer bytes
plus a run record, cursor and heap entry, checked at compile time against
16,640. The fixed 16 MiB covers the 1 MiB section and read buffers, both
98,304-byte source buffers, small columns and fixed descriptors.
Lengths or caps are known before large allocation. A resident limit
must also cover allocator rounding and retention, executable, stack,
runtime and any input producers. A failed system allocation can still
terminate the worker.

Given actual file length F ≤ I, opening and replay request at most
F + 16 MiB + max(8W, heap charge) in this model. Each column must fit
in the remaining declared bytes before allocation. Neither a second
image nor scratch arrays indexed by every distinct label are retained.
A heap is allocated only after validation ends. PSO uses at most 16S
bytes, SOP and OSP at most 24P each, and the other orders use no heap.

| N, S, P bounds | Build vectors | Logical image | Open and five orders at ceiling | PSO at ceiling |
|---|---:|---:|---:|---:|
| 100,000,000 / 100,000,000 / 8,604 | 3,434,469,843 | 2,367,904,953 | 2,397,182,169 | 3,984,682,169 |
| 1,253,567,798 / 92,498,623 / 8,604 | 10,588,212,291 | 21,750,296,393 | 21,923,769,585 | 23,247,051,577 |

The table gives static ceilings. No billion-row execution is implied.

## Scan algorithms and limitations

SPO walks the local start words and follows sampled inverses. POS walks
the posting start words and uses the direct slots. Both consume each
stored boundary word of the driven axis once, bypassing singleton and
all-unit directories. OPS visits labels in OP order and selects
individual posting intervals. PSO merges a sorted stream per subject,
draining a whole predicate run before advancing its cursor. A heap
entry is (predicate, subject rank, local slot). SOP merges the
object-sorted predicate runs of one subject, and OSP merges
subject-sorted postings of one object. A group entry is (next
secondary ID or rank, predicate, cursor, end). There are at most P
nonempty runs in either group. Strict per-run order and the heap key
establish global order, with exact reference equality checked separately.

Heap work is at most O(N log(2+S)) for PSO and O(N log(2+P)) for SOP
and OSP. The OP build costs O(D log(2+P)) comparisons on D distinct
labels. Sparse subject lookups can add O(N log(2+S)). Charge direct and
sampled inverse fetches, predicate rank searches on mixed pages, and
binary select on nonsequential directories in addition. SOP can visit
a local slot multiple times. Large PSO heaps and inverse accesses can
have poor locality. These algorithms establish a bounded route, with
no throughput guarantee.

The [process fixture](native_points.py) independently computes vector
and file ceilings including the maximum u32 dimensions, generates
canonical and native sorted references and compares image bytes from
paired feeds. It tests one-byte short allowances, repeated launch on
a nonempty path, truncated and extra references, and a corrupted header
that passes the metadata gate but fails full opening. See the
[structural receipts](../../results/staircase/native-points.tsv) for
five synthetic inputs. The six order columns are nominal packed scan
bytes. No elapsed comparisons are used.
