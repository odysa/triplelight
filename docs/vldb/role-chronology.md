# Terminal rank masks and meeting order

This is a pre-run registration for the research-only weighted role
worker. Use source `eec45222a686a01d05a115c5eaa3a888908fd7d0` and the
[earlier prefix and suffix controls](role-suffix.md). The workload is a
single predicate and two bags of bound endpoint IDs. The output is a
weighted reachability count under plus or star on active vertices.
Each record in the public schedule represents one fresh worker process.

```mermaid
flowchart TB
  subgraph Before
    A[Reached owner] --> B[Hash of first generation]
    C[Positive literal prefix] --> D[Smaller hash iteration]
  end
  subgraph After
    E[Every arrival] --> F[Advance the list cut]
    F --> G[Optional leader filter]
    G --> H[Opposite factor rank]
    H --> I[Prior and recent masks]
    I --> J[Direct decisions and closed suffix]
    K[Distinct positive arrivals] --> L[Membership sets]
    K --> M[Optional chronological trail]
    M --> N[Smaller trail forward or backward]
    L --> N
  end
```

## Why two generations suffice

At a boundary between lists, every owner reached in a completed list
provides the same direct witness, independent of which list reached it
first. The current sorted list is different. A representative may have
appeared while a larger alias of that owner is still in the unconsumed
suffix. Let `P` denote ranks witnessed in a prior list, `R` ranks first
seen in this list, and `t` the last delivered ID in this list. For
a demanded endpoint of rank `i` and literal `x`, test

```text
i in P  or  (i in R and t >= x).
```

Initially both sets are empty. At a positive arrival update `t`
unconditionally. If the owner is demanded and absent from both sets,
insert its rank into `R`. At list end transfer `R` to `P` and clear
`R`. Induction on arrivals and ends identifies `P` exactly with earlier
generations of the previous hash horizon and `R` with the current
generation. Only the latter case consults the cut. At closure every set
bit belongs to `P`. Iterating those ranks supplies the same owner keys
to the [closed suffix formula](role-suffix.md). The fold admission price
changes from usable hash capacity to the number of present bits.
Report that change explicitly even if no folds differ.

Ranks are local encounter positions in the opposite demand axis. A
single owner with many literals consumes one bit. Neither the selected
occurrence nor its payment location changes. Both axes must fit 128
ranks each, including any reserved missing class in the rank count.
Overflow on either side keeps the projected hash implementation for
the entire call. The logical record limit still charges one entry per
present owner. Actual register bytes use the compiled size, including
padding, even for empty sets. A fixed register may cost more than a
sparse horizon.

**Leaders.** Each ordered adjacency emits the minimum literal in an
owner class before any nonminimum literal in that class. The compressed
projections retain that minimum even when they suppress later
continuations. Raw order is the singleton-class control. An alias
cannot perform the first insertion, so this arm omits only its
registration lookup. It must still advance `t`, even if it belongs
to a different class or has no demanded owner. Queue updates, positive
literal certificates, multiplicities and meeting witnesses retain
their original streams. This reasoning assumes exact equal-neighborhood
classes and the specified ordered arrival discipline.

## Which membership checks to perform first

Maintain the existing positive-literal membership set. In two additional
arms append each first positive arrival to an ordered vector, without
preseeding a root. A positive cycle may subsequently insert its root.
At the existing overlap check, scan the shorter vector from its start
or end, probing the other set. Break length ties toward the forward
cursor. The vector contains each set member exactly once, so either order
yields the identical existence test. The identity rule, direct-test
priority and paid cursor advances stay fixed. The position of the
first hit can vary between one and the length of the smaller set.
A failed overlap scans it all. Repeated misses can still be expensive.
This mechanism does not improve the worst-case overlap complexity.

Each appended word consumes another logical record. Account for active
payload, capacity, trail headers and a conservative simultaneous old
allocation at a growth, plus a copy bound. Released cursors relinquish
their live history. Extra allocation can cause a refusal. Comparisons
of event sequences require completion on both sides. No incomplete
observation enters a speed ratio. Counters measure implementation work.
Resident memory and elapsed latency require separate measurements.

## Frozen experiment

Use the 46 pairs of input image and request hashes from the earlier
ordered study, in order of row count and then label, star then plus.
For each, run the following arms in table order with the six projections
Marks, Stream, Cells, Coalesced, Group and Raw.

| Guard | Meeting order | Schedules | Slots |
|---|---|---|---:|
| mask | default | Forward, Reverse, Paired, Meeting | 2,208 |
| leaders | default | Forward, Reverse, Paired, Meeting | 2,208 |
| combined | oldest | Meeting | 552 |
| combined | newest | Meeting | 552 |
| leaders | oldest | Meeting | 552 |
| leaders | newest | Meeting | 552 |

There are 6,624 scheduled attempts. Compare Mask with the separately
measured Combined reference, Leaders with Mask, chronological order
against the corresponding default, and oldest against newest within
each guard. Split ordinary and joint keys, list wide fallbacks, and
keep every failure. Require the original typed mass and compare
directional events, list ends, rounds, billing, rejected lookups,
fold admissions, history allocation and overlap probes. Archive both
the matched and unmatched denominators. No shared-host timing ranking.

The [independent pre-run prediction](https://github.com/odysa/triplelight/tree/7b9bdfe0ca5f67a28beaa4a76cca62bc4387b1bb/docs/vldb)
uses explicit order and register reconstructions. The measured binary
SHA-256 is `f007f1232785ef98790362dee1df4ed6b63080b40ea3a5cbf3f6e48c559ad602`.
The host schedule SHA-256 is
`629eb2fbee2ab27d3b45203e3e223f10c5a37cd7ab33c9c030f29f992512ee3d`.
The portable commands below regenerate each request from verified
inputs. Build from the pinned source in `bench/vldb/unified`. Set
`image`, `packet` and `newdir` per invocation. Pass `--joint` for joint
images and `--star --active-identities` for the star cases. For the last
four arms specify `--reuse oldest` or `--reuse newest` and request only
Meeting.

```sh
cargo build --locked --release --manifest-path trial/Cargo.toml --features fiber --bin relation-trial
python3 -B trial/roles.py "$worker" "$image" "$packet" "$newdir" \
  --timeout 420 --positions --retire --guard "$guard" $joint $star \
  --policies Forward Reverse Paired Meeting --modes Marks Stream Cells Coalesced Group Raw
```
