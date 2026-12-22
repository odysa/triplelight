# Reversible orientation between sampled permutation anchors

A [single point image](native-points.md) stores a mapping π from POS
posting slots to SPO local slots. Its sampled inverse can dominate
subject-driven reads. This experiment changes the direction in which
the **private, decoded** payload is convenient to read. It keeps one
payload throughout and leaves the canonical file untouched.

```text
Prior     direct posting → local        sampled walk local → posting
                        π with fixed backward shortcuts

Now       shared read ← exclusive transition → shared read
           A → x → y → z → B                  A → z → y → x → B
           A ←──────────── B                  A ←──────────── B
            fixed sampled shortcut             same sampled shortcut
                    ↓                                 ↓
           logical π and π⁻¹                   logical π and π⁻¹
```

## Representation theorem

Take any permutation of N slots with the existing stride h=16.
A short cycle of length at most h has no marks. Partition each longer
cycle at its marks, starting at its smallest slot. Each gap includes
its initial mark A and every interior slot, excluding terminal mark B.
The gap owns the outgoing fields at those included slots. Short cycles
each form one group, choosing their minimum as A and writing B=A.
The shortcut of each long-cycle mark B records A. Every group has
length k≤h. Its physical path consists of k successors, ending at B.

**Claim.** Independently for each group, reverse the order of its
interior slots while retaining A, B and the shortcut table. The
physical array q remains a permutation with exactly the same canonical
sample positions and shortcut records. Given its direction for each
group, either logical neighbor can be recovered in at most h probes
to q and O(h) mark probes. A predecessor in a reversed group needs
one probe to q. Different adjacent groups can have opposite directions.

**Proof.** The source sets partition the slots. The target sets also
partition the slots, since each mark ends exactly one gap. Reversing
the interiors preserves each pair of sets and every group length.
Thus every slot still has one predecessor and one successor. The cycle
partition, cycle minima and distances from the minima to their marks
are unchanged. The unmodified verifier for the mark table consequently
accepts q. This is not sufficient to use q directly as the RDF order.
A read must first recover the logical mapping.

An outgoing request belongs to the group containing its argument.
An incoming request at a mark B belongs to the group starting at
the stored previous mark A. At all other slots both requests belong
to the same group. A canonical group uses ordinary direct access and
the ordinary sampled inverse, both confined to its own source fields.
Here are the exceptional cases in a reversed group.

* At the initial mark A, the logical successor is the last interior
  slot reached before the next mark B, or B for an empty interior.
* At the terminal mark B, the logical predecessor is q[A], replacing
  B by A if the interior is empty.
* At an interior slot x, the logical predecessor is q[x], replacing
  terminal B by the shortcut value A.
* The logical successor of interior x is its physical predecessor.
  There is one exception. If the physical predecessor is A, return B.
  To recover it, follow q from x to B, jump to A and resume until the
  field targeting x is found. Retain B for the first probe after the
  jump. The two walked pieces total k probes.
* Short cycles need no mark adjustment. A forward traversal until
  the target recurs yields its physical predecessor. A single probe
  yields its physical successor.

This proves both directions including k=1,2 and positive self loops.
The original scan and merge algorithms see precisely their old slot
values, so [every strict order](universal-points.md) is preserved.

**Costs and a lower bound for this encoding.** For k≥3 every outgoing
field in a flipped group changes. The anchor acquires a different
interior successor. Each interior slot acquires its former predecessor
with A replaced by B at the boundary. Neither can equal its previous
successor. For k≤2 no field changes. This gives exactly
Σ k changed fields over switched groups of length at least three.
Any procedure targeting this physical encoding must change those
fields. A field can cross a packed word boundary. The implementation
stores only changed word fragments and meters repeated stores. Another
implementation could combine stores to the same word.

Let g be the number of groups of length at least three. Those g
independent reversals give 2^g distinct logical interpretations of
a fixed physical permutation with the same samples. To see this even
on RDF data, give each slot its own subject and its own PO label.
The two grouping directories are then all ones for every permutation.
Choose any subset of groups as logical reversals of the same q.
The canonical shortcut table is unchanged. An arbitrary assignment
therefore needs at least g bits of side information in the worst case
given q and the unmodified tables. This statement concerns the exposed
orientation family. It excludes fixed policies, arbitrary recodings
and representations that relinquish those independent choices.

## Transitions, charges and isolation

The executable has uniform Posting and Subject modes and a mixed Even
mode that reverses groups whose initial slot A is even. Even is a
deterministic stress test. The two uniform modes need no per-slot
direction table. Even pays one bit per slot, rounded up to words, so
an unmarked slot can determine its outgoing direction in constant time.
The tag of a mark refers to its outgoing group. In Even a canonical
inverse request can pay a repeated mark probe. The worker counts it.

On a transition, visit the smallest unseen slot, discover its owner
by following q to the next mark then the shortcut, or around the whole
short cycle. Collect that group's ordered slots in a fixed array.
Mark them visited, produce any new tags and update the changed fields
in disjoint source slots. Later groups use disjoint fields. Writing one
field preserves its word neighbors, including those belonging to
other groups. A request for the current mode is a no-op. Total work
for a transition is O(N) even with the discovery pass. The fields
used to find the owner are a subset of the group's fields.

For N supplied as the positive row limit, let W=ceil(N/64),
b=ceil(log₂ N), C=ceil(Nb/32768). The admission bound in bytes is

```text
image + 16 MiB + 8(2W+C)
```

One W is the largest live direction table. A switch between the two
uniform modes avoids that allocation. A second W covers the visited
bitmap, disjoint in lifetime from the opening proof and scan heap or
bitmap. The C words count one bit per possible dirty 64-byte line
of packed successor data. The worker does not retain both old and new
tags. The three-mode transition graph requires at most one. Capped
dimensions allow empty graphs. Temporary vectors exclude stack,
process overhead, source generation, file cache and allocator slack.
The driver and worker RSS are separate observations.

Meter every old packed-field probe including the base and partial
word reads for replacements. `writes` counts changed 8-byte stores,
including multiple stores to the same word. The distinct changed
64-byte lines of the packed successor column are `lines`. This is
an exact column-relative invalidation count assuming a separately
aligned column and one invalidation per changed line per transition.
The tracking bitmap pays one word probe per store and one write per
newly dirty line. Tag initialization invalidates its new vector's
lines separately. Reads of old tags are counted with packed reads.
`tag_reads` and `tag_writes` track constructing new tags. Scratch
counters include initialization. No inferred CPU coherence, cache
replacement, page writeback, filesystem or hardware timing result
follows from this accounting.

The transition requires exclusive access to disposable decoded state.
There is no uncaught failure recovery or concurrent access during a
switch. A failed worker discards the entire private state. The command
opens its image read-only. It never rewrites that file. Serialization
is blocked in a noncanonical state. After restoration a streaming
comparison checks every serialized byte against a fresh read of the
source including EOF. This check reads the image once and streams the
same number of regenerated bytes. It is separate from scan and
transition charges. Operand-level readers do not retain decoded caches
across a switch.

## Relation to prior work

The starting point is the sampled cycle index of
[Munro, Raman, Raman and Rao](https://arxiv.org/abs/1108.1983).
[Barbay and Navarro](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.STACS.2009.1814)
also study bidirectional permutation compression through ordered
subsequences. In-place rearrangement and permutation inversion have a
substantial literature, including
[Fich, Munro and Poblete](https://doi.org/10.1137/S0097539792238649)
and [strictly in-place inversion](https://arxiv.org/abs/2101.03978).
Those questions concern transforming or representing permutations.
Our narrower question keeps the logical permutation, grouping
directories and sampled links fixed, permits independently reversing
physical interiors and charges the work to move between states.
We use auxiliary bitmaps and make no claim to a general inversion
or succinct-permutation breakthrough.

## Commands and registered comparison

Use the radical directory and a private output directory. Feature
`orientation` enables this separate worker path. Ordinary commands
still create canonical point images. The `orient` command takes a path,
three positive limits, a vector allowance and a lowercase order.
It expects five concatenated independent native-order reference
streams on stdin, N actual distinct triples per stream.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="orientation"' --cfg 'feature="footprint"' \
  study/points.rs -o "$OUT/turn"
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="orientation"' --cfg 'feature="footprint"' \
  --cfg 'feature="stair-frontier"' --test study/points.rs -o "$OUT/tests"
"$OUT/tests" --test-threads=1
python3 -B study/fixtures/turn_points.py "$OUT/generated.jsonl" --worker "$OUT/turn"
python3 -B study/fixtures/turn_points.py "$OUT/training.jsonl" --worker "$OUT/turn" --sources "$ROOT"
```

The [driver](turn_points.py) retains the previous 15 generated graphs
plus three forced cycle families. They cover every remainder modulo
16, a mix of singleton and two-element cycles, and disjoint short and
long cycles. The four training graphs use the same prior input hashes.
One low-priority local worker. Keep a free-volume floor of 15 GiB,
16 MiB file limit, 180 s child timeout and 2 GiB observed RSS guard.
Retain all failures. Shared-host structural evidence only.

Build one private image per graph. For each order independently,
open the canonical image once. Use the existing sweep for SOP, PSO
and OSP and the existing direct traversal for SPO, POS and OPS. Run

```text
Posting → Subject → Even → Subject → Posting
```

Compare every tuple at every stage to the independent native stream.
Require the same reads at both Posting and both Subject stages,
unchanged scan scratch, exact admission, prior image hashes and prior
canonical scan and opening counters when available. Recheck the file
hash and compare its raw bytes to a fresh serialization of the restored
state. A separate [oracle](turn_oracle.py) derives the permutation
from sorted row indices, enumerates its cycles explicitly and checks
all movement fields including packed splits, shared dirty lines, tag
traffic, workspace and repeated probes. Before either panel check the
one-byte-short budget and truncated and excess references for all six
orders. Unit tests also check every permutation through eight slots
and all 4,096 binary × binary × ternary relations.

**Crossover fixed in advance.** For k repeats of a scan, compare k
Posting scans with a move to Subject, k Subject scans and restoration.
Exclude the forced Even excursion from that hypothetical workload but
report all four movements independently. The move price T sums packed
reads and writes, new tag reads and writes and scratch reads and writes
for transitions 1 and 4. The dirty line price I charges 64 bytes per
changed line of the payload and new tags over those transitions. For
λ in {0,1} and scan charges R in Posting and Q in Subject, the first
strict win is floor((T+λI)/(R−Q))+1 if R>Q and never otherwise.
The scan heap traffic is identical and cancels. For the six-order sum
assume one residency and one pair of moves, a derived comparison.
Every measured order has its own fresh open and forced sequence.
Opening, external feeds and the final verification are separate.
