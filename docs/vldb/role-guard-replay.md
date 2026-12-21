# Replaying the ordered endpoint guard

The [forecast](role-guard-forecast.md) fixes the original weighted
demands, positive distances and event counts. The
[independent verifier](role_guard_native.py) does not import the
reader or the launcher's verdict logic. It verifies the prior
forecast hash, all assigned jobs, the source and release for local
runs, packet and image pins, complete ordered factors, outcome,
resource status, guard choice and all forecast counters. The
archive path authenticates the index and its compressed members.
Every result has a count for each direction. The reports cannot
establish equality of individual event sequences.

```mermaid
flowchart LR
  subgraph first["First release"]
    P[Registered schedules] --> R[Original requests]
    R --> J[2,256 assigned jobs]
  end
  subgraph after["Corrected order"]
    C[Two unchanged collision inputs] --> D[48 new jobs]
    J --> E[Compare matching requests]
    D --> E
  end
  F[Independent product forecasts] --> J
  F --> D
```

Each of 26 ordinary and 20 supplemental panels has a positive
and a reflexive query. Each query uses six projections and
four search policies. The 2,208 selected jobs also have **48**
fallback controls on the two star collision panels. Of those,
40 abandon the selection and begin with empty raw cursors. The
eight Raw projections have no collisions and keep the guard.
Even on fallback, the original collision count must survive.
Every term with positive weight on both axes participates in
a known positive path on at least one side of the distance
matrix. This separately justifies every paid identity, even
when that term has no positive cycle. A matrix of all zeros
would not prove membership in the active graph.

## Separating the corrected release

The [correction](role-guard-order.md) repeats the 48 selected,
star collision jobs only. No first-release job is overwritten.
The comparison reads both sets of requests byte for byte and
compares every field of each result except the durations `ns`,
`open_ns` and `prepare.ns`. Five of 48 first-release jobs have
one more reuse than predicted. All 48 corrected jobs agree with
every frozen logical field. There are exactly 43 unchanged result
objects outside the three duration fields.

| Role Reverse slot | Projection | Reuse | ID comparisons | Peak occupied table bytes | Peak capacity bytes |
|---|---|---:|---:|---:|---:|
| 6 | Marks | 13 → 12 | 3 → 7 | 96 → 64 | 192 → 96 |
| 7 | Stream | 13 → 12 | 3 → 7 | 96 → 64 | 192 → 96 |
| 8 | Cells | 13 → 12 | 3 → 7 | 96 → 64 | 192 → 96 |
| 9 | Coalesced | 13 → 12 | 3 → 7 | 128 → 80 | 192 → 96 |
| 10 | Group | 13 → 12 | 129 → 133 | 128 → 80 | 192 → 96 |

The table covers all fields that changed outside the durations.
The source correction changed how many comparisons ran and how
many reverse cursors coexisted. These are post hoc table charges
excluding allocator overhead. Capacity denotes usable slots
times the payload width. The registration priced neither
physical capacity nor elapsed time.

**Why five misses?** In the [collision family](role_guard_cases.py)
the selected source IDs are $x,y,z,x-1$. The target IDs are
$y,x,z,z-1,y-1$. The role cursor for $y$ and $y-1$ first sees
a direct $x$, then a direct $y$, then must exhaust to disprove
$z$. This gives three strictly increasing stopping depths.
The first release skips the identity $y,y$ before visiting $z$
and does not test $y$ on this cursor until its second target.
The exhaustion at $z$ has already covered it. This saves one
charged test without saving an event. The cursor for $x$
exhausts on the first $y$, and that for $z$ on the first $x$.
Thus there are $3+1+1=5$ charged tests in the registered order
and four in the first execution, among 17 selected tests.
Joint classes separate $y$ from $y-1$ and give seven charged
tests in either order. The [test](test_role_guard_native.py)
also derives these counts at widths 2, 4 and 128 by inspecting
the original first lists.

## Regenerating a graph and its queries

The [generator](role_guard_builds.py) reproduces ten pairs of
input files and checks twenty archived synthetic images. Their
expanded length is 539,856 bytes. Every pair shares exactly one
ordered input between the separate and joint partitions. Raw
triples use three little-endian unsigned 64-bit IDs per record.
A [compressed build receipt](../../bench/results/role-prefix-panels/guard-builds.json.gz)
binds each original row file and packet to the build and image
digests. Each directory also gets the JSON request for the
selected star Meeting job on Marks, slot 18. Run from the
repository root with a new output path and a worker built from
`c5a8938c84d216a16c3e8785f2c30893ba7293f2`.

```sh
set -e
work=$(mktemp -d)
python3 -B -m docs.vldb.role_guard_builds --materialize "$work/products"
export TL_FIBER_GAP=bounded TL_FIBER_WALK=both TL_SUCCINCT_CUTS=span
for folder in "$work"/products/*; do
    for partition in role joint; do
        image="$folder/$partition.fresh"
        "$worker" "G-$partition" build "$folder/rows.bin" "$image"
        cmp "$image" "$folder/$partition.image"
        "$worker" "G-$partition" reach "$image" "$folder/meeting.json"
    done
done
```

In a local replay with an identical copy of the original worker,
all 20 builds reproduced the archived bytes. All 20 slot-18 responses
agreed outside the three clock fields. That equality is an observation.
Randomized table order can affect physical accounting in other trials.

## Verifying both archives

```sh
python3 -B -m unittest docs.vldb.test_role_guard_native
python3 -B -m docs.vldb.role_guard_native "$first" --manifest "$index" \
    --compare "$ordered" --compare-manifest "$second"
python3 -B -m docs.vldb.role_guard_native "$ordered" --ordered --manifest "$second"
```

Set `first` and `ordered` to the v7 and v8 archive roots.
`index` and `second` are the respective published SHA-256 values
of `index.json`. For the original local experiment folders omit both
manifest arguments. A partial check is available only on an unfinished
first release and cannot produce a paired comparison. The two
source revisions and exact binary digests are pinned in
[the verifier](role_guard_native.py). The second source is
`d32164f2a438c62cf9e4a745bd5277ed190d9dbe`.
