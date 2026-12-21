# Can the compressed relation drive a reachability join?

The `fiber` trial supports one positive-length path with one bound predicate.
A left and a right bag carry positive integer weights and bound dictionary
IDs. The output is the sum of the products of the endpoint weights over
reachable pairs. Repeated witnesses have no effect. Duplicate input rows
do. A diagonal answer needs a cycle. [The packets](../radical/results/spans/registry)
include independently computed minimum positive distances and the weighted
answer. This experiment covers this operator only. See [the bridge](README.md#typed-sparql-checks)
for the separate RDF and SPARQL checks.

```mermaid
flowchart LR
  subgraph Before
    A[Two weighted bags] --> B[Product of demands]
    C[Explicit graph] --> D[BFS per endpoint]
    B --> D --> E[Positive distances and count]
  end
  subgraph After
    F[Two weighted bags] --> G[Coalesce equal roles with weights]
    H[Quotient relation and ordered alias maps] --> I[Resumable heads in both directions]
    G --> J[Iterate remaining root pairs]
    J --> I --> K[Reuse arrivals and exhaustion]
    K --> L[Check an actual RDF witness] --> M[Weighted count]
    K --> J
  end
```

A subject class can differ from a term's object class. A bidirectional
search that compares their unrelated representatives could certify a
spurious path. The trial separates an arrival from its continuation,
and only accepts meetings backed by an original ID. The independent
[role model](../../../../docs/vldb/role-refinement.md) and
[alias tests](../../../../docs/vldb/role-masks.md) describe the invariant.
The measured policies include both one-way orders, balanced direct
search, its early-stop control, and balanced search with meetings.

## Replay

From the repository root, replay the archived physical attempts, compare
their counters with the independent schedules and regenerate the matched
summary. This works without the original snapshots or binaries.

```sh
python3 -B -m unittest docs.vldb.test_role_archive docs.vldb.test_role_prices
python3 -B -m docs.vldb.role_archive | cmp - bench/results/role-prefix-panels/physical.json
```

The [archive](../../../results/role-prefix-panels/captures.json.gz)
contains the plans, requests, process outputs, resources and verdicts.
The measured builds were
[the seek control](https://github.com/odysa/triplelight/commit/bff0df90ef5380f574d85a0d9bdcc135716346f1)
and [the resumable reader](https://github.com/odysa/triplelight/commit/6866874df37349c6b62e7f23adf74136260cad62).
The initial five graphs use those separate binaries. The eight extra
YAGO packets compare the two settings within the second binary. Several samples
share the same physical source.

For a fresh trial, follow [the build and input instructions](README.md).
For example, from this directory, with the matching compact SPO snapshot
and the mixed packet already generated, use this command sequence.

```sh
cargo build --locked --release --features fiber
q=../radical/results/spans/registry/pilot-compact.json
python3 -B matrix.py "$bin/relation-trial" input mixed classes --starts 1 \
  --arms G-role-span-bounded G-joint-span-bounded
python3 -B roles.py "$bin/relation-trial" classes/00-G-role-span-bounded/image "$q" seek
python3 -B roles.py "$bin/relation-trial" classes/00-G-role-span-bounded/image "$q" resume --positions
python3 -B roles.py "$bin/relation-trial" classes/00-G-joint-span-bounded/image "$q" joint --positions --joint
```

The runner returns nonzero for any refusal and retains that attempt.
Each policy and projection has its own process. The two inputs, host,
reader, record limits, projected alias bounds and binary identities
are recorded. The logical limit is 4,194,304 live records with separate
mask and owner caps. RSS includes other memory. The raw Mac data include
concurrent work, so timings and CPU are diagnostic only.

## What improved

[The paired report](../../../results/role-prefix-panels/physical.json)
sums counters across matched complete pairs. GB here is decimal and
measures logical reader work. Repeated visits count repeatedly. Physical
disk traffic, open costs, wall time and the input dictionary are outside
that counter.

| Slice | Matched | Both refused | Seeks before → after | Search GB before → after | Including preparation GB before → after |
|---|---:|---:|---:|---:|---:|
| Initial five, both layouts | 240 | 10 | 126,225,838 → 7,960,894 | 256.197 → 137.117 | 280.135 → 161.055 |
| Extra YAGO, separate classes | 192 | 0 | 298,895 → 113,553 | 1.263 → 0.809 | 74.965 → 74.512 |
| Extra YAGO, joint classes | 192 | 0 | 348,147 → 116,151 | 1.519 → 0.959 | 1.519 → 0.959 |

All 624 completed pairs agree on answers, event counts, meetings, reuse
and peak logical records. Every pair improves both seeks and accounted
reads. In the second row, setup leaves only a 0.6% aggregate read saving.
The first campaign omitted the streaming projection. Its 50 additional
treatment attempts include two further refusals. In total, 1,296 of
1,318 launches returned verified answers. All 22 rejections were
reverse-only budget failures on the skew input. The paired table
excludes partial work and retains both-refused counts.

On 10M triples the separate-class meeting policy with marks used 49,602
events against a certified minimum of 30,093 in the [literal meeting
model](../../../../docs/vldb/role-events.md), or 1.65 times optimum.
Forward search used 223,541. Switching to resumable positions cut seeks
from 41,335 to 2,890. Streaming the marks removed 58,897,576 bytes of
setup with the same 93,189,472 bytes of search and 144,405 logical peak
records in that example. The [exposure analysis](../../../../docs/vldb/role-exposure.md)
explains when recomputation costs more. The event bound does not price
alias preparation, CPU time, memory pressure or I/O.
