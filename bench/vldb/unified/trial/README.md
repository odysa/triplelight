# Comparing six logical orders on one set of IDs

A request always carries the same global term IDs, including rare literal tags.
The relation controls choose their own physical encodings. Every arm must
restore from its own serialized image, answer the same ordered requests and
submit to the same result consumer. Experimental images are disposable.
The production store never opens an experimental format.

```mermaid
flowchart TB
  subgraph Before
    D[Succinct checker]
    E[Tile checker]
    F[Grammar checker]
    N[Production adapter]
  end
  subgraph After
    X[Native store] --> I[Sorted distinct SPO]
    X --> A[Attached native reader]
    I --> B[Isolated builder]
    B --> S[One persisted image]
    S --> V[Independent process for proof]
    S --> T[Independent process for timing]
    A --> V
    A --> T
    I --> O[Independent tuple oracle]
    O --> C[Check every slot]
    T --> C
    V --> C
    S --> H[SPARQL bridge]
    X -->|Manifest and dictionary only| H
    H --> R[Typed answers over IDs, owned values and HTTP]
  end
```

See the [reverse admission controls](reverse_study/tiered.md) for the
bounded postings, compressed intersections and [100M operation
replay](../../../results/unified-reverse-01/README.md). The opt-in
[D-nibble study](../../../results/reverse-nibble-01/README.md) compares
packed postings against D-lists under the same byte budget.

## Reproduce the experiment

Run these commands from this directory. Use fresh output names. The example
requires Python 3.11 or newer and the pinned Rust toolchain. The isolated
Cargo workspace links the same engine code and the same contract to every
reader. `RAYON_NUM_THREADS=1` limits Rayon. The Linux trial uses mimalloc.

```sh
export RAYON_NUM_THREADS=1
export CARGO_TARGET_DIR="$PWD/target"
cargo build --locked --release --features fiber
cargo build --locked --release --manifest-path ../production/Cargo.toml --bin production-dump
cargo build --locked --release --manifest-path ../../../../Cargo.toml --features server --bin triplelight
bin="$CARGO_TARGET_DIR/release"
RELATION_TRIAL="$bin/relation-trial" python3 -B -m unittest test_matrix

# Place a fresh copy of the chosen N-Triples graph in input/graph.nt.
"$bin/triplelight" build-disk input/graph.nt input/db --build-external --parallel-load=1 --build-memory-mb=256
"$bin/production-dump" A input/db input/rows.bin > input/native.json
python3 -B questions.py input/rows.bin mixed --draws 17 --seed 21764
python3 -B matrix.py "$bin/relation-trial" input mixed mixed-run --starts 2
```

The mixed oracle is for manageable data. It holds Python triples and
sorts one full order at a time. It checks all six full sequences, fixed
prefixes, lower bounds, bounded ranges, all binding masks, contains,
three directions of adjacency, intersection, its count, a three-edge
join and a multiplicity-preserving sum. Uniform draws can yield empty
joins. Use the separately generated [positive packets](../panels)
to test nonempty postings and repeated projected values.

```sh
# Requires the exact compact rows.bin specified by the panel manifest.
arms=$(python3 -B -c 'from matrix import PRIMARY,ABLATIONS;print(*PRIMARY,*ABLATIONS)')
python3 -B matrix.py "$bin/relation-trial" input ../panels/yago/compact positive-run \
    --starts 2 --arms $arms --timeout 150
```

The [physical controls](../production) are `native` (attach the actual
four orders), `A` (rewritten four orders), `B` (six independent orders)
and `C` (eligible POS references into OSP). The latter three include
their image envelope. The native arm has no new build. Count its actual
native index once, excluding the adapter's 96-byte virtual envelope.
For candidates, report image size separately from image plus the frozen
native dictionary and manifest. This last number is the input footprint
of the bridge. It does not assert format compatibility.

The other primary arms are the [succinct relation](../succinct) D,
[adaptive relation](../adaptive) E, [grammar](../radical) F and
plain one, three cyclic and six-copy controls. [Recipes](recipes.rs)
select physical layouts. [The driver](matrix.py) records each process
option. D varies construction, slice pricing, pair seeks, intersection
and certificates. E varies anchors, their aggregate and pruning. F
varies the shape, direction and rectangular cover. Compare image hashes
before attributing any difference solely to an execution kernel.

## Measurement boundaries

* A start launches a build, proof and fresh timed process, except for
  the previously built native store. The next start reverses arm order.
  Each subsequent pair rotates once. Failed arms do not remove other
  planned starts. A cache failure remains a failed phase.
* Builds read already coded SPO into memory. Load, construction and
  flush including file sync have separate clocks. Only the original
  N-Triples ingest includes parsing, the term dictionary and external
  sort. Keep these costs distinct.
* A proof consumes the entire ordered sequence as little-endian u64
  fields. A scalar is an unsigned 128-bit value in low then high order.
  Timed execution keeps row count, a rotate-add fold and exact scalars.
  A fold is only a consistency check. The proof requires SHA-256 as well.
  A child emits one header and one record per request. Process startup,
  open and JSON formatting are outside operation time. The driver also
  retains whole-process wall time, CPU time, faults and peak RSS.
* The files in each child scratch directory are sampled every 10 ms in
  allocated 512-byte blocks during construction. This lower bound can
  miss brief, unlinked or external files. An empty sample does not prove
  a spill-free ingest. The persisted image is charged separately.
* Use `--input-cache cold --cache cold warm` on Linux to advise and
  check file pages with `mincore`. A single verified cold process begins
  a packet cold. Its later operations can reuse earlier reads. Readers
  may load or reconstruct indexes on open. No device, CPU or per-query
  cold state follows from this procedure. The default cache label is
  unknown. A zero block-I/O counter can be an OS limitation.
* Logical read bytes include repeated reads by metered implementations.
  Unmetered readers report null. Keep sort, buffering and decoding work
  separate from hardware I/O and from peak live allocation.

## Typed SPARQL checks

Use a frozen paired `queries.json` and `manifest.json` containing the
N-Triples digest, row count, per-query digest, order flag and a typed
reference. The native release directory contains `revision`, `triplelight`,
`wdbench-ids` and `wdbench-owned`. Add `wdbench-probe` for native traces.
The [bridge](../bridge) rechecks the complete SPO identity on startup.

```sh
export PYTHONPATH="$PWD:$PWD/../..:$PWD/../../wdbench:$PWD/../../system"
python3 -B answers.py input "$SUITE" positive-run "$bin/relation-trial" "$NATIVE" sparql-run \
  --image-start 0 --arms native A D E F --modes ids owned http --diagnostics
```

Each request consumes its complete result subject to fixed caps.
An unavailable worker produces explicit missing slots for the rest
of its process. Failed starts, partial bodies, typed mismatches, rows
without independent references and timeouts require separate reporting.
Diagnostic IDs use their own process. No trace timing is pooled with
uninstrumented execution. Use `--strategy paired --factor retire
--frames carry --window adaptive` for an explicit joined execution
control and keep a default run. No recipe changes production defaults.

## Weighted reachability

[Run the compressed reachability join and replay all 1,318 launches](roles.md).

### Learning repeated endpoint roles within a count

In a `G-role` or `G-joint` reach request using `"projection":"Stream"`, the optional
field `"learn":["reciprocal",131072]` enables a query-local table with a 128 KiB
cell budget. Omitting the field keeps ordinary Stream. This is a diagnostic
over bound endpoint bags. It adds no state to the on-disk relation.

* `roles` remembers the expandable representative or absence of a role.
  One byte can encode an inactive role or a live owner at distance 0 through
  125 from the literal. Larger distances leave that role unknown.
* `reciprocal` also uses a real posting head as evidence for the reached
  role and remembers empty alias ranges on resume.
* `singletons` additionally counts certain marks implicitly. The ordinary
  set stays in place until a singleton qualifies. A row with both kinds
  of marks stores its set header and count together in a separate allocation.

Let U be the sum of the two compressed endpoint alphabet sizes. On head
delivery U+1 we attempt to allocate two lanes per ID between the smallest and
largest endpoint heads. The first U deliveries perform no table
initialization. A width overflow, refusal or unrepresentable interval disables the
table for this call. Even after activation, a missed cell uses the original
lookup. An alias outside the covered range always misses. The table is
released on all exits including a logical budget refusal.

A lane stores a role across all labels. An actual head
on a posting proves it represents itself in its **reached** role. Only a
lookup or a posting in the opposite direction can establish its
**continuation** role. An alias may have different outgoing edges from
its incoming leader. An empty continuation alias range plus a live
self-representative means that no other ID has that continuation.
The sorted row cannot revisit the ID itself. Omitting that key from
the set therefore changes no future membership test. Each omitted key
still consumes one logical record until the same end or release event.
Induction over row resumes preserves delivered events, heap transitions,
guard thresholds and logical budget failures. The optimization changes
lookup work and preserves the competitive bound on events.

`learning.bytes` counts retained cell capacity. `learning.header_bytes`
is cumulative payload allocated for mixed rows, outside the table cap.
Neither includes allocator metadata. The record limit and process RSS
remain separate. Table probes contribute to logical read bytes, while
`learning.writes` reports lane updates separately from initialization.
The count clock includes allocation and deallocation.

### Skipping aliases with ordered role evidence

Use `"projection":"Gaps"` for an independent streaming ablation. The
optional `learn` setting also works here. No mask, new persistent array
or witness table is required. When a relation stores terminal IDs outside
its alphabets, use Stream's lookup and merge throughout.

* In a joint partition, an alias has the same reached and continuation
  roles as its leader. The leader occurs first. Two different live leaders
  have different continuation keys. Returning just the sorted posting
  heads preserves every delivery, including a head with no continuation.
  Check activity on the opposite axis even for a real posting head.
* For separate roles, consider a dead alias with at least eight remaining
  members in its owner interval. A live ID must occur in the opposite
  head alphabet or its exception alphabet. Take the smaller of their
  ordered successors and seek this owner's remaining interval to that
  floor. No successor means the interval is finished. Do not touch other
  owner tails or the pending head. The head alphabet alone would miss a
  live alias whose continuation belongs to another leader.

In either case only suppressed members disappear. Induction over resumptions
preserves the delivered IDs, cuts, continuation keys and end events. Live
marks on separate roles are unchanged. An owner has at most one pending
tail, and a skipped suffix can remove that tail earlier. Joint search needs
neither tails nor marks. At a given merge position the new set of live
records is a subset of the original set. A record cap can therefore admit
additional successful counts. We do not claim identical refusals.
The eight-member threshold is a heuristic. A failed seek can increase work.

`gaps.direct_heads` counts joint deliveries. On separate roles
`gaps.probes` counts gap checks and `gaps.skipped_aliases` counts excluded
positions in their owner intervals. Early termination may leave part of
a skipped interval unread even in Stream. Use `search.alias_reads` to
compare actual alias deliveries to the heap, and include the seek work.

### Reusing earlier completed rows

With `"guard":"selected"`, Meeting and the default separate credit
policy, two more projections compare the same guarded products.
Both keep the direct terminal register. Neither uses a row mask.

* `Indexed` delivers Gaps events and stores the least positive literal
  per live continuation class in the discovery table.
* `First` uses the same index and suppresses repeated posting heads
  together with their entire delayed intervals. On a first posting,
  deliver its head. An alias survives only when it lowers the least
  positive literal of a live continuation class, including its first
  positive arrival. The seed alone is never positive.

The least common positive literal x is a witness at any two raw pauses.
A previously reached smaller y with the same continuation as x would
also occur earlier in the opposite ordered row that delivered x. Then
y would already be common. Therefore each side retains x and still has
it as the least positive literal of its class. A Boolean visited flag
would lose the proof when a larger ID was reached first.

A leader can occur only once in a row. The cursor completes one row
before starting another, so a positively recorded leader encountered
again certifies that the entire interval has already been considered.
Any new terminal class still pays for its first head. Guarded credit
matches raw direct hits at the lifts of retained cuts, including row ends.
The ordered-product prefix bound applies to positive paths. Identity
payments for star are checked separately.

`first.repeated_heads` counts entire postings skipped. `first.dominated`
counts live aliases that fail the decrease test. Neither counter includes
physical work still needed to find a head. Fewer events can move one
cursor farther while another advances less. A four-node regression takes
13 paired rounds and 64 peak records with Indexed, versus 12 rounds
and 66 records with First. At a limit of 64 the latter refuses the
whole product. Do not infer a memory or latency bound from rounds.

### Compressed one-step path diagnostic on E

Use `relation-trial E layer IMAGE BATCH.json` after building an E image.
The first Linux integration at 5217ef18 failed Clippy because the standalone
query operators had no caller in the common executable. This operation
exposes the same owner and frontier kernels through a cross-check.

```json
{"predicate":1,"lanes":[[[2,3],[4]],[[2],[4,5]]],"bounded":true,"access":"local","expansion":"exact"}
```

Each of 1–64 lanes specifies two endpoint **sets**. Project the number of
distinct edges in each rectangle, then transfer the lane masks through the
same immutable relation in both directions. A nonzero count must agree with
the existence of a reachable endpoint on each side. This checks a single
predicate hop. It deliberately does not count SPARQL bags or compute a
transitive closure. Tests use an independent set of input triples and
also check absent predicates, repeated IDs and a full 64-lane mask.

Use `bounded` for the axis budget instead of the fused projection.
Local strips support neighbors, split, density and exact transfer. Handles
support neighbors and exact. Incidence links use neighbors. Decode,
registration and layer times are separate. The count always runs first,
so this check alone cannot compare cold latency. A moved handle registry
contains only the selected predicate. Its retained count covers the edges
there, while local access owns the original image and retains no extra
handle records. Reported counters are logical work, separate from RSS.

The optional layer access `paid-80` selects `Access::Paid(80)` with
`neighbors` only. Errors during transfer stop the run. The unselected
policies retain their previous choices.

Run `relation-trial E verify-leaf SPO CAP` for a diagnostic on a sorted
24-byte little-endian SPO input. Duplicate triples collapse first. Each
contiguous run with a common predicate is split at CAP (1 to 256 rows).
For each strip the verifier checks the original encoding and the two
endpoint projections. It builds a separate sorted label map, compares both
degree vectors with the input and the restored relation, then checks all
six orders and strict continuations after the middle row. The reported
leaf count is before the three variants. Read bytes count work on direct
readers only. Reference sort, materialization and map costs make this a
correctness test. Never include this command in query timings.

The initial integration failed the warning gate on unused reader surfaces
and an unchecked expansion result. The first comparison also missed the
restored degree path. The live adapter now checks those APIs against
independent input counts, and propagates expansion errors.

### Coverage of pending expansions

The optional `Cover` projection uses the same guard, order and meeting
policy as `First`. It separates the two jobs of a newly arrived ID.
It may certify a path even when expanding its list cannot discover
any new destination.

For each cursor keep one entry per promised destination class. A
class is present if the initial list or a previously queued continuation
promises it. The optional value is the smallest *positive* predecessor
seen so far. Looking at the seed list creates empty entries. It does
not establish positive evidence for the seed or pay a direct hit.
For an arrival x, scan the compressed heads in its continuation, lowering
each predecessor to x if possible. Deliver x if it improves any value
or gives the first head of a destination class. Queue a new list only
if it promises a previously unpromised class.

Two facts make these decisions safe for a single predicate.

* If x is the least common positive ID, consider the opposing sorted
  row through which x arrived. A smaller positive predecessor of that
  row on this cursor would already be common. Thus x must have lowered
  the corresponding minimum. The symmetric argument keeps x on the
  other cursor. A prior smaller ID in the same continuation makes
  this scan unnecessary. A repeated posting also repeats its entire
  previous interval.
* A promised class will be delivered in full before the new list
  would begin. Removing such a list preserves first positive arrivals
  and FIFO order. Never cancel a queued list on the strength of a
  promise made by a later arrival. Direct credit still comes only
  from the original ordered traversal at a guarded cut.

`cover.heads` counts the extra head probes in `cover.rows` lookaheads.
They are included in physical work. `seeded` and `promised` count
distinct insertions from seeds and other rows. `improvements` counts
new positive minima, `excluded` counts additional suppressed aliases
and `redundant` counts first live continuations spared a queue slot.
Each map entry consumes a logical record. Table capacity is metered
separately from worker RSS and allocator internals.

A single direct answer can require looking through a high-degree
successor. The hub test charges 128 new entries in just one round.
A 64-record cap admits First and rejects Cover. The experiment makes
no bound on extra probes relative to an early-stopping search.

### Reusing both positions of a decoded edge

For an opt-in experiment on flat posting lists set `"positions":true`
and `"routes":["both",131072]` on a reach request. This cache lives
for one count. The cap covers the two arrays of cells together, and is
independent of `learn`, the logical record limit and process RSS.

Consider a physical posting (s, p, o). A forward decode at position i
already determines its terminal position j. A reverse decode at j
recovers i. The two positions are global across predicates within their
respective directions. A forward miss writes o at i and can also write s
at j. A reverse miss does the converse. Each ID is a physical list head.
A lookup leaves alias enumeration, positive-return tests and payments
to the original operator. Only an actual read can populate either cell.

* `local` installs only the requested endpoint.
* `both` also installs its mate, replacing any colliding entry.
* `empty` installs the mate only into a vacant cell.
* `delayed` serves 1,024 physical positions without a table, then
  follows `both`.

Each direction has the same power-of-two slot count S. For position
i the address selects i modulo S. A 32-bit cell stores one provenance
bit, an exact endpoint delta against the smallest role ID and the full
quotient floor(i / S) plus one. Zero denotes vacancy. A matching tag and
slot therefore identify a single position, even when several positions
compete for that slot. A tag mismatch, an unrepresentable value or a
failed allocation falls back to ordinary decoding. The two directions
can have different delta widths. Non-flat lists use the existing cursor.

The `links` report separates hits on partner installations from all
hits. A hit should save exactly one decoded head. It does not remove a
logical arrival. Compare identical schedules and charge setup, reads,
replacement and memory even on inputs with no hits. Omitting `routes`
retains the existing path. No persisted relation or server option changes.
