# Training protocol for the six-order binary grammar

This is a local structural comparison. The four real training
sources have been used before. There is no held-out transfer,
latency, cloud experiment or production recommendation here.

```text
Earlier    same canonical dumps → axial universal controls
                                   ↓ disjoint historical receipts
Now        pinned canonical dumps + fixed shuffled control
                    → points → pairs → greedy
                             ↓
             audited images + role labels + independent sort checks
```

## Immutable inputs

* Source `f527853833ef8d13e64e7accaf87d1c3ca6c4ef7` implements
  [the bounded representation and workload](separable-wire.md).
  Build once with Rust 1.100.0 as described below.
* Ascending distinct binary SPO dumps for pilot-ontology,
  pilot-citations, pilot-compact and pilot-expanded, in that order.
  Each must match the corresponding SHA-256 in
  [the input registry](head_pairs/audit.py). Verify again after
  each trial. No other external graph is authorized.
* The fifth graph comes from [shuffled](separable_wire.py).
  It has 8,193 distinct IDs per role, including a partial final
  page. S increases across nearly all of u64. P and O use
  independently shuffled, high-width, distinct arithmetic
  permutations. The generator consumes a single deterministic
  state in two successive shuffles. The expected SHA-256 is
  `3ee5b4eb5dddba5e085a2a8d94a09e7c561e1963f951ba6bfd10784c7f65a9f2`.
  This is incompressible by run sharing, without any claim of
  information-theoretic randomness.
* The descriptive prior is the universal arm of the
  [axial training ledger](../../results/axial/check.jsonl), SHA-256
  `565cc3dff873068a648d83e06422de3db26d55f3e6372a2cae1c09308baf8fe7`.
  Its geometry, page sizes and index work differ. Reuse only its
  common real graph input identities, full scans, largest tails,
  prescribed probes and image bytes. Report every direction of
  the differences, including penalties for early stop, opening
  resources and extra navigation. No control is selected by these
  results.

## Denominator, controls and criteria

Exactly 15 graph-policy trials in source order, then
`points`, `pairs`, `greedy` within each graph. Each trial
includes a fresh stream build, reopen and check in separate
processes. Retain every refusal, interruption and disagreement,
including unavailable subsequent stages. An incomplete ledger
remains an interrupted attempt. The primary comparisons pair greedy
with both hard caps. Compare to prior universal descriptively
on matched inputs. No mode changes after seeing
outcomes.

Each source and decoded relation is required to be strictly SPO.
The Rust checker verifies image reserialization, every row in
all six sorts, largest-tail output chosen by first lexicographic
tie, boundary probes and direct self-intersections. For each
order, positions (0,N−1), (floor(N/8),floor(3N/4)) and
(floor(N/2),floor(N/2)) define three enclosing ID boxes.
The checker verifies all box counts and stops after at most seven
outputs in each corresponding first-coordinate range.
Every charge is retained. The [independent decoder](separable_wire.py)
recreates the role runs by sorting source fields, repacks every
delta, checks exact page and command bytes, verifies the source
split extrema and all monotone omissions. On every 97th page
starting with zero and the last page of greedy, test all internal
packet boundaries for maximality by recursive split search over
the six original lexicographic keys. Force the exact control
boundaries everywhere.

Report the whole size and disjoint payload, navigation and
framing. Charge packet root masks, sparse occupancy, all
commands including zero fillers, and eight-byte directory
offsets. Each stored command contributes six topology bits and
two sign bits. Report internal branches, reversal totals,
numbers collapsed jointly and by role, and declines. Denote
the logical internal count by h=N−packets. For each role X let
L_X count branch nodes having a reversal in the X-leading order
at that node or below it. The number with identity traversal
in X is h−L_X, including all logically omitted subtrees.
L_S=0 by construction. The joint collapsed count subtracts the
union of P-live and O-live nodes from h. These are logical
labels. The actual physical signs include one per P and O
for each stored slot, including any logically unnecessary one.
The dependent SOP, POS and OPS reversals due only to tied leading
roles are recorded separately. ID coalescing is N minus each
per-role run count. These decompositions describe different
phenomena and their savings must not be added.

## Resource limits and commands

One serial low-priority worker. Start above 16 GiB free and
retain 15 GiB plus a 32,000,000-byte image allowance at every
stage. Disposable storage ≤150 MiB. The process wrapper limits
each file to 32,000,000 bytes, allows 180 seconds per Rust stage,
and rejects peak RSS at or above 2 GiB. Capture the driver's
cumulative peak RSS separately. Report nominal reads, full
decodes, sorted and buffered positions, peak resident memory and
correctness only. Start and end timestamps are for auditing.
Other shared activity precludes timing claims.

```sh
nice -n19 rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  study/separable.rs -o "$WORKER"
nice -n19 "$WORKER"
nice -n19 python3 -B study/fixtures/separable_panel.py "$NEW_LEDGER" \
  --worker "$WORKER" --sources "$SOURCE_ROOT"
python3 -B study/fixtures/separable_panel.py "$NEW_LEDGER"
```

The [panel driver](separable_panel.py) stores source, script and
worker identities. Review checks all complete records and the
ordered denominator, without rebuilding any image.
