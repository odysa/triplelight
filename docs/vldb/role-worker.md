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

## Sealed worker panels

The four compressed campaigns preserve 9,516 invocations in 48,412
files. Each panel contains the plan followed by all requests,
resource reports, verdicts and both output streams. The
[workflow](../../.github/workflows/unified.yml) gives the complete
commands to replay them without access to a specific host. Verify
the manifest separately from its contents. Each launch was the
release build of `bench/vldb/unified/trial` with feature `fiber`.

| Study | Archive | Jobs | Worker source |
|---|---|---:|---|
| [Terminal support](role-support.md) | [v3](../../bench/results/role-recovery-v3/index.json) | 2,652 | `6f64b38af84820de1b9a3d2640c9e7550a7baa25` |
| [Discovery](role-reuse.md) | [v4](../../bench/results/role-recovery-v4/index.json) | 4,680 | `7c93e4f2b313f5d82bd84481211014674e12471a` |
| [Seed return](role-seed.md) | [v5](../../bench/results/role-recovery-v5/index.json) | 1,248 | `950a19fccfe770682009708ed74fa3f70d207843` |
| [Sorted runs](role-vector.md) | [v6](../../bench/results/role-recovery-v6/index.json) | 936 | `0873e34ef0f99f9aa4bbbc6c54502617cfeed376` |

| Archive | SHA-256 of index.json | SHA-256 of worker binary |
|---|---|---|
| v3 | `a591fdd017eb61494c88f0878c752d73284425a69f3de1a86750c8b91c082c19` | `be723a07132a1904f7680c07135d719c09d9dc872c0ba005021e4f1e1e78a465` |
| v4 | `5bede3867afc7380a2d95d94c3e6e2a31f3a1c44f2a49e646c5e1aafa52d1d79` | `19875e2561f9209512159eabbf59fa410a10b9dc21b88b9283636786f3fe5bab` |
| v5 | `befa1853e241dd2853fe1311703d9b3f96f0cd83908476a485165ef1414c71d3` | `c1b0caf3c9bb506a0de3f8c777373264964015f721f5b1e324dc088ed5e91002` |
| v6 | `7540b5a044e2fb7a5a60a115afe027f9acc642d04ee371ed778ce97b8cb3403b` | `036dcb46fbef9530f30fa8781f50e589b5f8c890ca58228cf2f9a9db5c8684de` |

## Cross-checks and negative results

For Meeting, the G11 epoch variant reduced the logical record peak
and reserved capacity on all 156 matched inputs. Occupied bytes fell
on 136 and **rose on 12**. The 496 prepaid pairs took 1,834 probes
instead of 496. The two measures of space and the work to reconstruct
a credit matter even when the path and its weight are unchanged.

The G13 worker met all 936 admission, movement and capacity checks.
In each direct policy, stopping sorted insertion at 8, 64 or never
gave a guaranteed steady capacity saving over Late on 132, 151 or
156 of 156 cases. During replacement, 16, 14 or 8 cases respectively
exceeded the steady Late baseline. Removing the cutoff cost **794,898,715
shifted words** across the 156 cases, compared with 10,154 at 8.
The [movement ledger](role-vector.md) also counts migration and
copying. These observations support bounding the time spent on
insertion. They do not establish a preferred cutoff for SPARQL
requests, an RSS improvement or a latency win. Width stress and
alias controls are separate from the 9,516 ordinary attempts.
