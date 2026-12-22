# Smaller grouped reads under a live workspace limit

On the [WDBench POS screen](packed-source-fences.md), 119 of 248
skewed subsets would exceed the empty 64 MiB setting's local owner
budget. A smaller source buffer can fund all 119 with an estimated
**two additional grouped source reads** across those subsets, relative
to giving each scan enough memory for its original request. Already
committed memory can make that trade much worse. At 192 KiB of
competition the model adds 478 reads. At 256 KiB even the narrowest
source cannot rescue a single certain refusal.

This result is conditional on forcing these physical plans. No new
WDBench queries were run. The implementation and
[registered sensitivity grid](packed-budget-protocol.md) keep the
optimization disabled by default.

## Allocation rule

The original rolling reader reserves `B + C` bytes. Here `C` is its
source payload cap, at most 256 KiB. `B` includes all target credit,
candidate and staging arrays, and the source decoder. Only the source
payload can vary. A single batch can share memory between stages and
continues to use its original admission rule.

```mermaid
flowchart LR
  subgraph Before
    A[One exact debit] --> B[Full grouping or no output]
  end
  subgraph Opt-in
    C[Same maximum B plus C] --> D[Check minimum under owner lock]
    D --> E{Minimum feasible?}
    E -->|No| F[No debit or output]
    E -->|Yes| G[Debit available amount up to maximum]
    G --> H[Release lock]
    H --> I[Scan with exact grant minus B]
    I --> J[Same target and callbacks]
    J --> K[Release entire debit]
  end
```

For configured floor `F` the minimum is `B + min(C,F)`. A short
span can pay less than `F` because it already contains every required
frame. All larger caps allow at least one maximum-size ordinary V5
triple frame, 27 + 24 × 256 = 6,171 B. Let `A` denote observed free
credit after any required reclamation. If the minimum fits, the
debit is `min(A,B+C)` and the source receives `min(C,A−B)`. This
maximizes grouping capacity subject to the current balance and all
existing target and fixed debits.

All admissions acquire the same directory lock. No reader or
callback runs under the lock. Existing charges may drop concurrently
and increase the balance. An idle revocable source can be retired
only under the lock. If free credit suffices for the minimum, keep
such sources. Otherwise first establish whether all idle sources
could cover the deficit. If feasible retire in directory order
until the minimum fits. Leave pinned sources, target masks and
ordinary postings alone. A failing reservation issues no partial
debit. The selected cap travels in the same `TailRange` as the scan.
The guard refunds the entire paid amount through normal completion,
failure, nested execution or cancellation.

The caller must request `TL_PACKED_SCRATCH=roles` or `single`,
`TL_PACKED_BORROW=0` and `TL_PACKED_SOURCE_FLOOR=frame` or a decimal
floor from 6,171 through 262,144 B. Absent, invalid and out-of-range
settings retain ordinary behavior. The read control applies to
rolling unshared, unprojected V5 sources. It preserves fixed-workspace,
single-batch, V6 and borrowed modes. The usual compressed-operator
settings are still required. With `TL_PACKED_TRACE=1`,
`packed_read_floor` records the original request, minimum, ceiling,
floor, actual debit and selected read cap. Refusal records both
debit and cap as zero.

## Bound and transfer

In these WDBench cases there are at most three targets. Let `T` be
the payload cap of the largest target under
`TL_PACKED_TARGET_LIMIT=span` with grouped target planning disabled.
The two V5 decoders pay 12 KiB each. With 64-bit pointers, 1,024
candidate slots and at most three target carry buffers, `B = T +
86,016`. At the maximum `T = 262,144`, a 589,824 B gross POS owner
less its 776 B directory can supply up to 240,888 source bytes.
The implementation derives its bound from the actual query,
including larger fan-in, other target layouts and observed occupancy.
No specific cache size or WDBench cutoff enters the reader.

The [transfer program](../bench/vldb/wdbench/source_budget.py)
runs the frozen subset screen. It prices both the full posting
and the unavoidable enclosing frames from each forced interval.
For every case these endpoints select the same batching regime.
Source and target charges are monotone in the enclosing spans,
including the source reader's 64-frame inspection limit. Under a
fixed competing debit each subset gets one of the following outcomes.

* The maximum charge fits at the original size.
* A smaller grant always fits and the original request always fails.
* The minimum possible charge exceeds available credit.
* Rank evidence permits more than one outcome. These remain
  indeterminate and do not contribute to guaranteed grants.

For consecutive frames of positive width let `N(J,c)` be the
number of greedy reads of interval `J` with cap `c`. Replacing any
shorter first read by the greedy one shortens the remaining suffix
and cannot increase its minimum partition count. Induction proves
optimality, so `N` is monotone under interval inclusion and
nonincreasing in `c`. A successful scan without cancellation reads
the same bytes at either cap, preserving frame and callback order.

For compulsory interior `I`, full interval `U` and contiguous
encoded request `J`, we have `I ⊆ J ⊆ U`. For possible smaller caps
in `[c₁,c₂]` and original maximum `M = 262144`, the increase lies in

```text
max(0, N(I,c₂) − N(U,M))  …  N(U,c₁) − N(I,M).
```

The original request might have a smaller cap when its entire source
fits. This yields exactly the same grouped count as `M`. The formula
assumes both arms see the same boundary cache behavior. A separately
retried trailing frame can add up to one read per scan if a previously
cached hint is invalidated. It cancels in the paired difference under
that assumption. The receipt separates this possible retry from
grouped logical reads. Partial operating-system reads, target reads,
rank discovery and elapsed time are outside these figures.

## Sensitivity

The [receipt](../bench/results/vldb-packed-source-fences/budget.json)
retains all 132 cells. All 431 written subsets are accounted for.
Seventy-six have a short or unavailable input and 107 have insufficient
skew. Of the remaining 248, exactly 170 represent an entire eligible
group. A 256 KiB floor reproduces the disabled admission decisions.
The final column gives the largest tested floor admitting all earlier
refusals. No floor was selected using these results.

| Pinned KiB | Subsets full / reduced / refused / unknown | Whole groups full / reduced / refused / unknown | Added reads subsets / whole | Largest passing floor KiB |
|---:|---:|---:|---:|---:|
| 0 | 129 / 119 / 0 / 0 | 105 / 65 / 0 / 0 | 2 / 2 | 224 |
| 32 | 129 / 119 / 0 / 0 | 105 / 65 / 0 / 0 | 18 / 12 | 192 |
| 64 | 129 / 119 / 0 / 0 | 105 / 65 / 0 / 0 | 39 / 29 | 128 |
| 128 | 129 / 119 / 0 / 0 | 105 / 65 / 0 / 0 | 112 / 80 | 64 |
| 192 | 129 / 119 / 0 / 0 | 105 / 65 / 0 / 0 | 478 / 328 | 32 |
| 256 | 27 / 0 / 217 / 4 | 23 / 0 / 144 / 3 | 0 / 0 | None |

Counts use the one-frame floor. For the first five rows all
reduced grants would otherwise decline. The lower and upper bounds
on added grouped reads coincide. The hypothetical original reader
with full funding needs 312 grouped reads for all subsets and 218
for whole groups. The last row's zero covers only guaranteed grants.
No work is imputed to an unknown or refused plan.

Native tests compare source order and counts against generated IDs
for pair and three-way requests, including insufficient live credit,
one-byte thresholds, idle and pinned sources, a blocked consumer,
V6 exclusion and a corrupted frame after earlier output. The latter
propagates an error. A late scalar retry would duplicate output.

## Reproduction

```sh
cargo +1.100.0 test --locked -p triplelight-storage --lib '::window::'
w=bench/vldb/wdbench
z=bench/results/vldb-packed-source-fences
python3 -B -m unittest discover -s "$w" -p 'test_source*.py'
shasum -a 256 "$z/budget.json"
```

The SHA-256 is
`9251cb0f49f695153a41772fd59a892ca5f37a85e26f4bc1fc14fc4da6912d29`.
Using the exact [pinned inputs](packed-source-fences.md#reproduction-and-evidence),
regenerate the aggregate model with

```sh
python3 -B "$w/source_budget.py" "$source" "$store" > budget.json
cmp budget.json "$z/budget.json"
```

No host timings or server latency claims follow from the allocation
model. A greater number of local grants can increase decoded work,
physical reads and time spent holding an owner's last available byte.
