# Physical replay of the discovery forecasts

These readers check two physical campaigns against earlier
independent ledgers. Both use the checked [G10 baseline](role-support.md#physical-replay).
They never import the worker or its verdict logic. The physical
reports expose aggregate counts by direction, including
rounds, starts, early credits and list ends. They do not identify
each event. Always distinguish a matching traversal total from
a comparison of every ordered arrival.

```mermaid
flowchart LR
  subgraph before["G10"]
    O[Sealed support prices] --> C[Physical reference]
  end
  subgraph after["Invariant checks"]
    C --> R[Image, demand, schedule, releases]
    D[G11 discovery forecast] --> W[Logical record peak]
    S[G12 seed forecast] --> B[Table occupancies and capacities]
    R --> V[Per-slot comparison]
    W --> V
    B --> V
  end
```

## Commands

From the repository root, let `G10` name the pinned v3 compressed
archive. For original campaigns point `G11` and `G12` at the
output directories with source and worker. For [compressed
campaigns](role_worker.py) point them at their respective
archive directories and add `--manifest SHA256` using the
published checksum of that campaign's `index.json`. The code
checks all compressed bytes, multiplicities and internal names.
The optional `--partial` flag applies only to live outputs.
Omit `--stress` when the separate raw capacity panels are
unavailable. The [G11 verifier](role_reuse_native.py) needs
the separation outputs and input folder. The [G12 verifier](role_seed_native.py)
takes the four family folders as a group and compiles two
independent profilers to regenerate the inputs to the cap tests.

```sh
python3 -B -m docs.vldb.role_reuse_native "$G11" "$G10" \
    --stress "$THRESHOLDS/separation" "$SEPARATION"
python3 -B -m docs.vldb.role_seed_native "$G12" "$G10" \
    --stress "$SEED_THRESHOLDS" "$SEED_INPUTS"
python3 -B -m unittest docs.vldb.test_role_worker
```

The full G11 comparison requires 4,680 cases across two
partitions, thirteen workloads, six projections, five schedules
and six representations. The [discovery ledger](role-reuse.md)
pins logical charges. The G12 prices for these earlier
representations are a retrospective check. G12's new methods
were forecast [before launch](role-seed.md). Native attempts
use 420 seconds against 180 for the older controls. Do not
infer elapsed-time effects. Hash iteration can also change
the number of membership probes even when a price is tied.

## G12 observations

Every one of 1,248 Meeting trials matched the registered
answer, events by direction, peak records and occupied bytes.
The capacity measurements all lie inside the projected ranges,
and coincided here with the ideal projection. Only 485
predictions had identical lower and upper capacity bounds.
Every treatment saw the same 1,213,058 first live arrivals
and 2,830 decreases across its 156 inputs. The seed forecast
identifies 320 positive returns, none through another member
of the starting class. See the additional
[alias controls](role-seed-alias.md).

For each choice of direct table, compare with delayed map
insertion and the ordinary logical seed charge. Values count
the 156 inputs separately for each policy. The table measures
usable slots in bytes, including live direct tables.

| Change from Seed | Lower capacity | Equal | Higher | Lower occupied, explicit | Lower occupied, epoch |
|---|---:|---:|---:|---:|---:|
| Charge seed late | 0 | 156 | 0 | 0 | 0 |
| Use one word for joint and Raw | 91 | 65 | 0 | 91 | 91 |
| Separate initial exceptions | 147 | 1 | 8 | 152 | 151 |

Late charging reduced the logical peak in all cases without
changing either measured byte quantity. All eight split
regressions concern separate roles on the two YAGO subclass
projections, using Marks, Stream, Cells and Coalesced. Splitting
raised the peak from 11,256 to 11,584 bytes for explicit direct
keys and from 11,208 to 11,536 for epoch. Paying the same 496
prepaid pairs needed 496 explicit probes and 1,834 epoch probes.

The four width-128 stress panels recorded 384 exact outcomes
and 384 one-short refusals. Every exact capacity was uniquely
predicted. The recorded stresses and ordinary cases are distinct
populations and use the same release binary.
