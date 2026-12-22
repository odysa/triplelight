# Staircase structural panel

Registered 2026-12-22 at 00:34 UTC after the exhaustive
[tiny frontier](../../results/staircase/README.md) and before this
comparative run. The algebraic chain counts and the small controls
are known. All real inputs are training data. No clock or held-out
claim. Retain every incomplete call and all preregistered omissions.

## Inputs and arms

Use [seven deterministic synthetic inputs](../stairs/probe.rs).
Identity has 32,768 rows on an increasing diagonal. Falling reverses
the slope. Coupled uses 4,096 translates of the six-cell adversary.
Square is a full 128 by 128 block. Strip gives row i all eight
columns i through i+7. Repeated gives every 64 consecutive rows
one common set of eight. Shuffled maps 32,768 distinct subjects to
objects by an odd affine permutation. All have predicate 7.

Use the existing ontology, citations, compact and expanded SPO
training projections and their [pinned source hashes](head_pairs/audit.py).
These related panels do not represent four independent corpora.
Every case uses the identical unsigned RDF IDs and ordered graph.
External term strings are excluded.

```text
Known SPO → independent projection and set oracle
         → original / guarded / mirror → reopen → probes and all orders
         → Pair or Exact × Scan or Sweep → reopen → probes and admitted orders
```

The three prior F runs grammars use Reverse with the original column,
Reverse with the guarded catalog, then Mirrored with the same guarded
catalog. Both new methods use that guarded catalog too. Compare all
seven arms over all eleven inputs. No selector or post-hoc substitution.
Expect one staircase for identity, N for falling, and 4,097 versus two
on coupled. Expect navigation pressure when few links survive. Test
whether chain savings actually transfer to whole images and reads.

## Measurements

Use nine SPO positions floor((2i+1)N/18) in order for i=0,…,8.
Count the exact triple and the tuple with its object's low bit flipped.
For SP and OP tails count, seek the actual third value, count the self
intersection, then intersect with the next sampled subject or object
cyclically, preserving the current P. Thus the 90-call packet has
18 seeks and each emits one triple. Raw ordered triples and exact
integer sets supply all expected answers. Report total nominal packed
bytes, decodes, buffered and sorted entries. Simulate empty eight-way
LRU over 64-byte serialized lines with 32 KiB and 2 MiB capacities.
Exclude hardware prefetch, query workspace and the caller. Omit that
simulation for Scan with over 65,536 chains, still checking the full
probe packet.

Compare all six complete output orders against independently sorted
raw rows. For Scan only, skip all six when 3K(S+D)>2²⁴. K is chain
count, S is subject count and D is label count. This evaluation threshold controls
the number of linear directory visits. The index supports the omitted
operations. Charge every emitted triple, queue
entry, sort and repeated column access. Opening includes validation
and reconstituting the activation directories. Its logical read bill
covers packed get calls, including temporary columns. It excludes
raw byte transfer, equality checks on backing words and native array
references. No CPU estimate is inferred from that counter.

Separate total image, label and subject catalog, edge payload,
navigation, replica and framing bytes. The catalog subtotal includes
the OP permutation. Incidence framing includes the initial 16 bytes.
Report per-process peaks for the entire driver, including source,
oracle, construction, serialized buffer, reopening and ordered checks.
Do not interpret these as isolated construction peaks.

## Execution

Follow [the compile command](../../results/staircase/README.md).
The registered Darwin worker digest is
`890696cefcd112af0d0e9d21f8dcfb660c7eec876d465d160c2d441859fbdd23`.
Use one low-priority worker at a time. The [runner](staircase.py)
uses the 180 second deadline per child, a 2 GiB RSS observation and
15 GiB free guard. Inputs are read-only. New output is private and
exclusive. The receipt stores diagnostic peak observations instead
of elapsed time. A rebuilt worker records its own digest.

```sh
cd study/fixtures
nice -n19 python3 -B staircase.py "$OUT/primary.jsonl" \
  --exe "$OUT/stairs" --sources "$BASE" --sha256 "$HASH"
python3 -B staircase.py "$OUT/primary.jsonl" --sha256 "$HASH"
```

The offline check verifies provenance, coverage, counter relationships
and the construction predictions. Source comparisons require the live
worker and the original inputs.
