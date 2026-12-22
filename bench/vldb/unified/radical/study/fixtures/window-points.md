# Sparse planning for one finite request sequence

A [whole-image cut](place-points.md) allocates a direction map for
general point queries and inspects every slot. This worker considers
a different, more restricted interface. It has the ordered list of
requested slots in advance. Once compiled, that list is the only
program allowed to read the private permutation until restoration.

```text
Before   all N slots → full incidence network → N direction bits
                ↓                                     ↓
         visit every gap ← two movements → arbitrary queries

Now      Q requests → role counts → gaps with incoming demand
                ↓                       ↓
          compiled entries ← cut on profitable candidates and lines
                ↓                       ↓
         same ordered queries      changed origins + line manifest
                └─ flip selected paths → serve → restore → byte check
```

## Why a bit per request suffices

Use the same [gap convention](turn-points.md). Sources on a marked
path A, x₁, …, xₖ₋₁, B exclude B. Their targets exclude A and
include B. An unmarked cycle starts at its minimum slot and ends
there. Marks partition each long cycle into paths. Thus the edge
into a mark belongs to its *previous* path, while the edge out of
the same mark belongs to its *next* path. The two choices may differ.

A direct query in the ordinary direction reads only its source.
The inverse walk follows physical successors to the terminal
mark B, jumps to A, then stops before traversing its starting
edge again. The opposite orientation reverses the interior while
keeping A and B fixed. Its inverse query checks the next physical
successor, correcting the endpoint through the retained shortcut.
Its direct query follows the reversed path and at most one retained
shortcut. The case distinctions in [the reader](../../incidence/cycle/orientation.rs)
ensure that even a query at a mark reads permutation fields only
in the required path. A mark probe or shortcut can be shared because
they are immutable. For an unmarked cycle, the same assertion follows
from closure of the cycle.

Therefore **one orientation bit in each compiled request** selects the
right uniform decoder, even on an image with mixed choices. No arbitrary
reader, scanner, serializer or second writer may see this intermediate
state. An instruction contains two u32 slots, a direction and a choice,
occupying 12 bytes on the tested ABI. The original 12-byte requests stay
alive. The compiler charges reading them twice and writing the separate
instruction vector. Each executed instruction has the same 12-byte
traffic as the control. Expected targets only check bounds and answers.
The executor runs the original order, repeating the whole sequence R
times. An ordinary witness failure triggers restoration before returning
an error. A process abort discards the private image.

## Exact objective

Call a gap or short cycle a group. Each incoming request discovers
its group by the previous mark or by a walk to the next mark followed
by the previous shortcut. For an unmarked cycle, rotate that path to
its minimum in scratch. The [role table](../../incidence/cycle/orientation/placement/window/demand.rs)
registers both directional assignments independently. All gaps with
incoming requests are discovered exactly once. Reversing a group cannot
reduce a direct query price. It already reads just one outgoing field
and the reverse path must read it too. Thus an undiscovered group
is unnecessary in the least optimum. The planner separately probes
each uncovered requested forward source once to price the baseline.

Let Z sum the k ordinary permutation probe prices over a group's sources.
Let G equal Z plus the mark probes on all interior positions and at B
on a marked path. On an unmarked cycle use only the interior positions.
This is the exact cost of gathering a path from its **known** origin.
Gathering it again in the reverse orientation visits the same charged
positions. Let F count changed word fragments, with multiplicity across
field overwrites, and L be the set of distinct changed 64-byte payload
lines. The compiler calculates them by shifting each field's XOR into
its old word position. A rewrite inspects Z bytes and stores 8F bytes.
Every source changes when k ≥ 3. At k ≤ 2 no physical change is needed,
though the inverse decoder can become cheaper.

For a group with ordinary service A and reversed service B, its
private benefit v is A−B for k ≤ 2, otherwise

    v = A − B − 2 (8 + G + Z + 8F).

The eight bytes pay for reading one origin in each pass. The set of
changed lines is invariant under restoration. Compile the union into
a unique manifest. In each pass consume one eight-byte manifest record
and charge one 64-byte invalidation per line. This is an accounting
model for a column aligned at a line boundary. No hardware flush is
claimed. For choices X the service price becomes

    Σ A − Σ_{g∈X} v_g + 144 |⋃_{g∈X} L_g|.

Exactly the [same closure argument](turn-closure.md) applies with
these revised private prices. A nonpositive offer can be omitted.
Every offer exceeding 144 times its own line count is forced.
The remaining implications share the cost of as-yet unpaid lines.
Use residual reachability to return the least optimum, so an exact tie
stays canonical. The control called Single applies forced choices only.
Both arms build the full residual cut on the compact instance for audit.
Stay skips planning and applies the original posting decoder in order.
Planning traffic is an **additional** cost outside this optimum.

## A sharp four-request lower bound for physical movement

For k ≥ 3, three inverse requests cannot pay even the private cost of
reversal, with every dirty line free. This holds for arbitrary variation
in width and word alignment within the canonical u32-sized permutation.
Count repetitions. Each source probe costs 16 or 24 bytes so Z ≥ 16k.
Every field changes at least one word fragment so F ≥ k. An active mark
column costs either 8 at every slot or between 16 and 24 at every slot.
Otherwise mark checks are free. Rank plus shortcut costs at most 48.

* On an unmarked cycle, ordinary inverse costs at most G+24.
  Reversed inverse costs at least 16. Subtract three times G+8
  from the private movement cost. The result is at least
  Z−8k−8 > 0, since G ≤ Z+24k.
* On a marked path with variable mark column, ordinary inverse costs
  at most G+48. Reversed inverse costs at least 48, paying either
  two marks and a field or a terminal mark, jump and field.
  Subtracting 3G leaves at least Z−8k+16 > 0.
* With constant marks, reversed inverse costs at least 32,
  ordinary inverse costs at most G+48, and G ≤ Z+8k.
  Subtracting three times G+16 leaves at least Z+8k−32 > 0.

All direct contributions to the gain are nonpositive. These inequalities
bound the number of groups needing any line incidences. The bound does
not rule out a decoder switch without physical movement. A two-cycle
with no global marks saves one packed probe on a single inverse request.

Four can suffice. For N=256 use two increasing 16-cycles on slots
0…15 and 16…31, one 17-cycle on 64…80 and fixed points elsewhere.
The two short cycles have Z=256, G=496 and F=16. Each ordinary
inverse costs 512 and a reversed inverse costs 48. Four per group save
1,856 against 1,776 private movement, leaving 80 each. Both groups
dirty the same one line. Together they save 16 after invalidations.
Either alone loses 64. This statement concerns **service**, before
paying for the compiler. The [test](../../incidence/cycle/orientation/placement/window/tests.rs)
checks all counts one through four and both exact and independent arms.

## Memory, work and limits

N, Q and QR fit u32. Q is the trace length before repetition. On a
64-bit target use the following upper bounds. G below is the group
count ceiling, distinct from the per-gap gathering price above.

    G = min(Q,N)
    M = min(G, floor(N/3), floor(QR/4))
    E = 2 min(N, 16M)
    L = min(E, ceil(N ceil(log₂ N) / 512))
    W(x) = 8 ceil(x/64)
    H(x) = 4 (x + next_power_of_two(2x)), H(0) = 0

There are at most G distinct incoming groups. At most M profitable
ones can require physical changes by the four-request bound.
At most two physical lines per field and 16 sources per group
give E incidences. H denotes a hash index of u32 ordinals and dense
u32 key list. Slots are at most half occupied. The leading allocation
figures in bytes are

| Live vectors | Ceiling |
|---|---:|
| Original trace and sparse role table | 12Q + H(G) + 16G |
| Offers, links and line ordinals | 24G + 4E + H(L) |
| Solving, including reverse arcs | 24(G+L+2) + 48(G+L+E) + W(G) + L |
| Emitting, including the solution bitmap | W(G) + 12Q + 8M + 9L |

Add the first two rows and the larger of the last two. Emission
retains the selected tags, discarding the remaining network first.
Actual allocation uses the incoming count for offers and shrinks
the network to the discovered groups and positive incidences.
Compilation includes all vector capacities. Replay is smaller and
uses stack arrays of fixed stride. Opening requires W(N) independently,
so add image bytes and the existing 16 MiB reserve to the **larger**
of W(N) and this planning bound. These are vector ceilings. Stack,
allocator metadata and unrelated process memory require a separate
RSS check.

For the 1,253,567,798-row ceiling, W(N) is 156,695,976 bytes. Each
of the following first three bounds fits within that opening scratch,
including the original requests. These are arithmetic bounds, with
no large graph opened.

| Q | R | Planner and trace ceiling in bytes |
|---:|---:|---:|
| 10,000 | 1 | 12,780,952 |
| 32,768 | 4 | 148,115,504 |
| 100,000 | 1 | 125,449,736 |
| 100,000 | 8 | 460,215,560 |

A larger repetition count does not increase the bound past R=4.
The asymptotic workspace is O(Q) for fixed stride beyond the image
and its checked opening. For the same 21,750,296,393-byte image
ceiling the first three use a total envelope of 21,923,769,585 bytes.
The earlier full advisor requires 248,258,557,262 bytes even when
Q=0. This is a change of interface. It makes no claim about the
performance of arbitrary queries or streaming a full billion-row
trace through a single window.

Both role and line dictionaries use deterministic linear probing.
Adversarial collisions can cost quadratic work. The solver adds at
most 144L augmentations, each scanning O(G+L+E) entries. Packed
discovery is linear in the number of groups and distinct forward
requests for fixed stride. Service is O(QR+G+L). The worker meters
actual vector touches and packed probes during planning separately
from application and serialization, including all failed economic
cases. The price omits arithmetic and makes no timing prediction.

## Registration and independent controls

The [worker](../../study/points/place.rs) accepts
`place IMAGE N S P Q R LIMIT window|single|stay`. Each stdin record
has a u32 source, u32 expected answer and one byte for the direction,
all little endian. Use zero for direct and one for inverse. The
[driver](window_points.py) builds each native image from separate SPO
and POS streams and launches three fresh worker processes at their
respective exact capacity bounds. Order codes 5, 6 and 7 respectively
denote Window, Single and Stay. Both optimizing processes report
the joint optimum's group count in `selected` and the independent
choice count in `forced`. Physical `switched0` omits decoder-only
choices and includes only the choices applied by that process.

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
  --cfg 'feature="orientation"' --cfg 'feature="placement"' \
  --cfg 'feature="footprint"' study/points.rs -o "$OUT/window"
python3 -B study/fixtures/window_points.py "$OUT/controls.jsonl" --worker "$OUT/window"
python3 -B study/fixtures/window_points.py "$OUT/unseen.jsonl" --worker "$OUT/window" --unseen
```

Freeze [the inputs](window_design.py), [raw-cycle prices](window_oracle.py)
and driver before launching these panels. The binary source is
`bd31b2b73f5fcdd18f821ef80ca2f4155bdc6264`. There are 20 structured
controls and 12 new fixed-seed synthetic transfers, hence 128 primary
worker calls. Ten controls use earlier deliberate fixtures for direct
comparison. The remainder include adversarial hashing, separate roles
on a mark, a single decoder switch, thresholds for sharing, few calls
on wide nonaligned slots and repeated windows. The new graphs use
three trace families crossed with four repetition counts. The earlier
eight synthetic transfers and all real graph panels remain closed.
Budget and malformed-record smoke checks on `all-gaps` precede both
runs. As in the original study, require one low-priority worker, 15 GiB
of free disk, 16 MiB per generated file, a two GiB observed RSS guard
and 180 s child timeout. Retain every failure. Compare logical service,
planning, memory, opening and correctness. No timing comparison.

The oracle evaluates every group, including those skipped by Window.
It independently computes every changed word and the manifest size
from raw SPO tuples, solves the uncontracted cut, exhaustively tests
up to twelve positive candidates and quotes the earlier uniform and
general tagged alternatives. Check total selected and forced counts,
both passes' reads, stores, line charges, manifests, all probe prices,
byte equality on restoration and reported capacity. Stay directly
checks the posting alternative. Whole-image Subject and Tagged are
oracle prices in this panel. Compare Window after planning to the
cheaper uniform service without planning. For positive service savings
G only, report the first strict win under identical reuse as
floor(planning/G)+1 intervals, still paying movement and restoration
in each. The binary executes one interval. Do not tune or retrain
on these observations.
