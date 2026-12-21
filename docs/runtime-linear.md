# Segmented linear frontier results

The [registered experiment](runtime-linear-plan.md) recovered the
depth-4,096 negative proof and saved one third of the frontier bytes
at equal capacity. **Leave the optimization opt-in.** A completed
negative proof can cost far more than ordinary execution. Skew still
makes the lookup sequence quadratic, even with a linear upper bound
on [split work](runtime-linear-tariff.md).

## Controls and verification

The measured revision was `f8936d2824cf4bc825842d29706b301e1105a7aa`,
using the ignored `spill` integration test with Rust 1.100.0 on a
shared local host. Two independent worker processes produced identical
ordered [traces](../bench/results/runtime-accounting/flow/linear.tsv.gz)
and [summaries](../bench/results/runtime-accounting/flow/linear-summary.json).
The uncompressed SHA-256 was
`2ff2249fdd1e89e73b2a79f81d9556c369491e49a156eaf271827f04225de0f6`.
The duplicate process checks repeatability. It contributes no additional
cases to the denominator.

All 4,312 registered calls completed with a recorded status. Exactly
3,300 returned the expected full typed bag and 1,012 hit the query
memory limit. The Python model matched every speculative counter and
outcome, including cutoffs. Every fallback retained the original
status, materialized row count and peak after accounting for the
separate prior speculation. Every successful empty proof materialized
zero rows. There were no aggregate or ticket-level answer discrepancies,
outstanding reservations or spills. Negative results remain in the trace.

### Counts per delivery interface

Each arm has 28 graphs × 11 settings. IDs with decoding and fully
owned execution had the following counts **each**. An empty proof can
avoid fallback. A witness still requires normal evaluation.

| Schedule | Index | OK | Memory | Empty | Witness | Work limit | Vertex limit | Workspace |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Disabled | none | 220 | 88 | 0 | 0 | 0 | 0 | 0 |
| Count | tiers | 238 | 70 | 70 | 70 | 32 | 8 | 128 |
| Count | linear | 248 | 60 | 122 | 122 | 32 | 4 | 28 |
| Align | tiers | 238 | 70 | 70 | 70 | 32 | 8 | 128 |
| Align | linear | 248 | 60 | 122 | 122 | 32 | 4 | 28 |
| Batch | tiers | 224 | 84 | 36 | 36 | 32 | 8 | 196 |
| Batch | linear | 234 | 74 | 88 | 88 | 32 | 4 | 96 |

Serial count and alignment agree in totals because this panel has
only one possible leading center. Their fixed-spoke calls differ.
The two interfaces and repeated thresholds are deliberate controls.
These counts are not independent trials of corpus performance.

### Paired comparisons

Comparing the linear arm to its tiered counterpart by IDs ticket,
each schedule recovered ten more successful answers, all small
empty fixtures at tight capacities. No successful baseline answer
became a refusal. Under the normal 32 MiB allowance all arms already
completed all 28 queries. The main proof recovery there is a change
in **how** a successful answer is established.

| Schedule | Work lower / equal / higher | Query peak lower / equal / higher |
|---|---:|---:|
| Count or align, each | 116 / 26 / 166 | 208 / 73 / 27 |
| Eight-lane batch | 100 / 26 / 182 | 156 / 85 / 67 |

Across these 308 serial count calls, total speculative work changed
from 8,066,586 to 7,101,440. More individual cells regressed than
improved. The skewed size distribution and early resource cutoffs
make this sum unsuitable as a speedup estimate. Smaller entries can
also fill a clipped allocation more completely. At 239 bytes for a
16-vertex chain miss both serial attempts failed to prove emptiness
and hit the ordinary memory limit. Tiers used 216 bytes and the linear
index used 224. At 240 bytes only the linear arm proved emptiness.

On the historical 4,096-vertex chain miss with normal limits, the
tiered index hit the work limit after 3,924 vertices. Linear finished
at 33,135 total units, including 20,836 frontier probes, of which
2,418 were candidate comparisons and 6,135 were split relinks.
There were 3,076 actual migrations, already counted among the relinks.
The serial peak changed from 98,280 to 65,520 bytes. **Disabled**
needed only 800 bytes. At depth 4,097 the linear walk stopped on
the vertex bound as predicted. The enabled serial peak exceeded
disabled on 231 of the 308 cells, equaled it on 69 and was lower on 8.

### Complete walks without byte or work pressure

Only the expanded serial count misses are shown below. Chain and
ordinary fan agree on corresponding rows. The low and high fixtures
force equal truncated hashes and all pair comparisons.

| Layout | Non-anchor IDs | Tiered work | Linear work | Linear candidate comparisons | Relinks | Migrations |
|---|---:|---:|---:|---:|---:|---:|
| Chain or fan | 15 | 83 | 128 | 8 | 18 | 7 |
| Chain or fan | 16 | 89 | 136 | 9 | 19 | 8 |
| Chain or fan | 4,095 | 68,751 | 33,135 | 2,418 | 6,135 | 3,076 |
| Chain or fan | 4,096 | 68,771 | 33,144 | 2,419 | 6,137 | 3,077 |
| Low | 64 | 2,426 | 2,475 | 2,016 | 63 | 0 |
| High | 64 | 2,426 | 2,532 | 2,016 | 120 | 120 |
| Low | 256 | 34,720 | 34,443 | 32,640 | 255 | 0 |
| High | 256 | 34,720 | 34,690 | 32,640 | 502 | 502 |
| Low | 384 | 76,900 | 76,363 | 73,536 | 511 | 0 |
| High | 384 | 76,900 | 76,354 | 73,536 | 502 | 502 |

Both 384-ID layouts hit the normal work cutoff in both index arms.
The eight-lane batch keeps another 128 bytes reserved throughout
the walk. It adds no useful gap sharing on these single-center graphs.
The [separate batched experiment](runtime-flow-physical.md) tests
multi-owner effects. Neither establishes latency gains, HTTP behavior,
a general memory win or any selection frequency on real workloads.

## Reproduction

The [registration](runtime-linear-plan.md) gives full worker commands.
For the archived verification use

```sh
python3 -B -m bench.vldb.component_flow.linear replay
python3 -B -m bench.vldb.component_flow.linear_check |
    cmp - bench/results/runtime-accounting/flow/linear-tariff.json
cargo test --locked -p triplelight-exec --lib join::support_guard
cargo test --locked -p triplelight --test spill component::
ci/deslop.sh
```

During development the first structural check exposed direct access
to segment storage. The segment now encapsulates capacity, allocation
and entry access and returns the new end ordinal on a successful grant.
No allowance was added. A separate workspace-wide formatting check
reported pre-existing changes in unrelated modules. Targeted rustfmt
checks on the changed Rust files passed.
