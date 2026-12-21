# A shared 256 KiB output buffer for POS

Reassigning idle pages across interleaved runs nearly halves paired
write requests relative to the [equal-slot selector](pos-buffer-results.md).
It also more than doubles measured logical copy volume. These observations
are from the isolated output stage on development graphs. They do not
establish an ingestion or query speedup.

```mermaid
flowchart LR
    subgraph Before
        P[Rank plan] --> F[Equal-slot schedules]
        F --> A[Bounded output]
    end
    subgraph After
        R[Rank plan] --> T[Original and equal-slot forecasts]
        R --> U[Page occupancy forecast]
        T --> D[Opt-in comparison]
        U --> D
        D --> O[Earlier writer on ties]
        D --> G[Separate payload and directory page lists]
        G --> H[Gather by in-place exchanges]
        H --> I[Paired output and verification]
        O --> I
    end
```

## Results

All 96 attempts appear in the [raw stream](../bench/results/vldb-pos-pool-v1/events.jsonl.gz).
Each arm produced 21 POS files. All 84 files had the same lengths and
SHA-256 digests as the earlier [physical controls](pos-order-results.md).
Twelve expected policy vetoes left empty output directories. The vetoes
occurred at the heavy price on synthetic V6, ontology and compact.
Every run's completion order, selected references, page pressure and
logical moves were independently replayed. All four arms emitted
20,381,604 bytes including headers and footers.

| Mode | Paired writes | All write requests | Inserted bytes | Moved bytes | Total logical copy bytes | Maximum worker RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| Original | 33,916 | 67,874 | 20,380,428 | 0 | 20,380,428 | 5,373,952 |
| Equal-slot auto | 1,035 | 2,112 | 20,189,566 | 2,177,064 | 22,366,630 | 5,603,328 |
| Forced pool | 521 | 1,084 | 20,321,102 | 39,255,040 | 59,576,142 | 5,472,256 |
| Mixed | 520 | 1,082 | 20,321,102 | 35,520,400 | 55,841,502 | 5,685,248 |

**All write requests** includes one header and one footer per file.
Counts are application-level positional writes, excluding kernel retries.
**Inserted** measures bytes copied into staging buffers, excluding direct
writes. **Moved** charges directory reversals in equal slots or both
destinations of every exchanged page. These logical byte counts exclude
initialization, stack temporaries, metadata, encoding and kernel traffic.
The pooled modes reserve 8 KiB for state and 248 KiB for data. The
Darwin ARM64 build measures 20 bytes per interval, 2,016 bytes for the
controller with 96 interval slots and 7,032 bytes total for the writer
and handle. Mixed increased worker RSS in 15 of 21 comparisons to
equal-slot auto. Worker RSS includes the rest of the isolated emitter.

The forced pool records 40,141 page grants, 38,335 exchanges, 143
stationary spans, 157 pressure cuts and 8 oversize cuts. At most 20
runs and all 496 pages were simultaneously live. Compared with equal
slots, 17 admitted cases take fewer paired writes, three tie and
one loses. On inline citations a single ascending chain is slightly
too long for three pool runs once metadata and page rounding are
charged. The earlier one-slot writer needs only three. Mixed service
chooses the earlier winner on this regression and on all ties.

Each cell below shows **equal-slot auto / forced pool / lower bound**
in write pairs. The [lower bound](pos-pool-bound.md) allows arbitrary
sharing of the full 256 KiB across forward runs. Its sum is 472.
The earlier equal-slot lower bound cannot be applied to the new pool.

| Graph | Inline | All eligible | Light | Heavy |
|---|---:|---:|---:|---:|
| Synthetic V5 | 85 / 31 / 26 | 72 / 31 / 26 | 74 / 30 / 26 | 83 / 32 / 26 |
| Synthetic V6 | 45 / 16 / 15 | 40 / 15 / 14 | 41 / 16 / 15 | veto |
| SP² V6 | 83 / 56 / 49 | 80 / 53 / 48 | 81 / 52 / 49 | 83 / 56 / 49 |
| Citations V6 | 3 / 4 / 3 | 1 / 1 / 1 | 2 / 2 / 2 | 3 / 3 / 3 |
| Ontology V6 | 9 / 5 / 5 | 9 / 5 / 5 | 9 / 5 / 5 | veto |
| Compact V6 | 78 / 36 / 35 | 77 / 36 / 35 | 77 / 36 / 35 | veto |

## Earlier alternatives

Two [offline pilots](../bench/results/vldb-pos-pool-v1/alternatives.json)
on the same schedules motivated the physical design. They did not
produce files. Both model the 256 KiB budget, without claiming a
complete implementation within the allowance.

First assign a fixed, possibly zero buffer to each maximal ascending
chain, charging 64 bytes of metadata per chain. A frame larger than
its buffer goes directly to output. For each chain, longest fitting
prefixes minimize the number of runs for any fixed capacity, since
taking a longer prefix cannot make the suffix harder. Enumerate the
cost for each whole number of allocation units. A knapsack dynamic
program chooses the lowest sum across chains under the total budget.
This is optimal for those static partitions, including foreknowledge
of all lengths.

| Allocation granularity | 8 KiB | 4 KiB | 2 KiB | 1 KiB | 512 B | 256 B |
|---|---:|---:|---:|---:|---:|---:|
| Pairs | 1,048 | 989 | 908 | 885 | 868 | 862 |

Second, reserve 8 KiB for metadata and a separate contiguous area for
the next completed run. Retain each active prefix in 512-byte pages,
packing payload and directory together. A run ends at a descent or
when the next frame would no longer fit in the output area. Evict a
largest retained prefix on pressure, breaking ties by latest next
arrival, and limit the number of retained prefixes to 128.

| Separate output area | 32 KiB | 64 KiB | 96 KiB | 128 KiB |
|---|---:|---:|---:|---:|
| Pairs | 900 | 669 | 679 | 767 |

The first design locks space to chains. The second reduces space
available for live prefixes. The in-place writer uses a shared pool
for both purposes. These design choices also change page rounding,
pressure and metadata. Their individual effects cannot be separated
from these two pilot totals.

## Local exchange guarantee

The [protocol](pos-pool-protocol.md) proves exchange optimality for
a fixed destination. For one retiring span of m logical pages, let
f be the maximum number already in place over all valid consecutive
destinations. Choosing a destination attaining f uses at most m−f
exchanges. Any possible target needs at least m−f pages to change
location. Each exchange can fix at most two, so this policy is
2-competitive for this span relative to the best target reachable by
page exchanges from the same initial permutation.

The bound is tight. In four pages let the required order be found at
physical positions (1,3,2). Both starts have one fixed page. Starting
at zero costs two exchanges and starting at one costs one. This is a
local bound only. The resulting permutation can affect later spans.
The [enumerator](../bench/vldb/packed_study/test_pool_model.py)
independently computes shortest paths over all permutations through
seven pages, checking 32,100 span-and-target combinations. Rust tests
also cover oversized frames, a single run longer than the arena,
stationary spans, disconnected completion orders, a full slot table
and a large predecessor that must evict itself.

## Interpretation

Fewer writes carry an explicit memory cost. The forced pool uses
2.66 times as much logical copy traffic as equal-slot auto on this
panel. The benefit therefore depends on the relative costs of
positional writes and memory traffic. Counts alone are insufficient
to change policy. All timings are retained on a shared Darwin ARM64
host with one trial per setting, fixed ordering and no cache control.
No default changes. The earlier [empty fixture failure](../bench/results/vldb-pos-pool-v1/empty-fixture.txt)
was a missing dummy header in the isolated test. Other cases had
implicitly created a hole through positional writes. The fixture now
creates the header even on empty output. The
[initial lint failure](../bench/results/vldb-pos-pool-v1/initial-clippy.txt)
was corrected before freezing the benchmark executable.

## Replay

Use the same six independent immutable stores, filesystem layout and
`pos_buffer_test` build procedure as [before](pos-buffer-results.md#reproduction),
substituting engine commit
[5bbc08b5](https://github.com/odysa/triplelight/commit/5bbc08b51a74e0fcd2e54b88513fecea255c1c2e).
Run the physical trial with
[8284e765](https://github.com/odysa/triplelight/commit/8284e765f11720dc1573ac961d899fdeb2b299b0).
Use the evidence revision for the remaining checks. The output and
scratch paths must be fresh. Physical replay retains all candidate
files outside the original stores.

```sh
P=bench/vldb/packed_study
python3 -B "$P/pool_trial.py" "$RELEASE" "$STORES" "$SCRATCH" "$OUTPUT"
python3 -B "$P/check_pool.py" "$OUTPUT" --details "$DETAILS"
python3 -B "$P/check_pool.py" bench/results/vldb-pos-pool-v1/events.jsonl.gz
python3 -B "$P/pool_alternatives.py" bench/results/vldb-pos-pool-v1/events.jsonl.gz
python3 -B -m unittest discover -s "$P" -p 'test_pool*.py'
```

For a full external build set `TL_POS_OUTPUT=stream` and
`TL_SHARED_POS=share` or `transpose`. `TL_POS_BUFFERS=pool` forces
the new writer. `TL_POS_BUFFERS=mixed` selects by predicted write
count against all previous choices. `auto` still considers only the
original writer and six fixed capacities. The default remains `off`.
`TL_POS_OUTPUT_TRACE=1` enables forecasts and page diagnostics.
Add `TL_POS_COPY_TRACE=1` to record the earlier writers' insertion
and reversal counts.
