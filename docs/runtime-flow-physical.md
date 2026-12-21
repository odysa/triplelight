# Batched component results

The [registration and architecture](runtime-flow-physical-plan.md)
at `af4430cc57b32235e383ad869e39dc44c58fd66b` cover 594 synthetic
RDF snapshots, 13 settings and two embedded result paths. The
single-threaded Rust test executable had SHA-256
`dbb03bbecc53fa4e7f7a6005b71093608fd0a79ea7f761aad370bee9852f7092`.
The [archived counters](../bench/results/runtime-accounting/flow/physical.tsv.gz)
and [summary](../bench/results/runtime-accounting/flow/physical-summary.json)
retain all **15,444 calls** from the first run. A second clean
process with the same binary produced the same 15,444 lines and
summary byte for byte. Both uncompressed streams have SHA-256
`40d03044ca65e125989bf5f0519f8d018ecf7d2421a0ddc7c0b8174d4aea9c7d`.
The second run is a determinism check, excluded from the main counts.

Every typed answer bag matched direct enumeration of primary
occurrences and the two disconnected bindings. Per-setting guard
counters also matched across result paths, including all seeded
omissions and every independently predicted posting operation.
There were no query errors, refusals, spills, unreleased reservations
or answer mismatches. Each enabled arm found 498 empty components
and 96 witnesses. The ordinary evaluator also completed all cases.

## Logical work on the IDs pass

All 594 fixtures contribute once per setting. Work adds dictionary,
closure, membership-table and initialization operations to the three
displayed request columns. It excludes ordinary evaluation and CPU
work to manage cursors, choose probes and serialize results.

| Setting | Leading seeks | Fixed seeks | Counts | Omitted winners | Work |
|---|---:|---:|---:|---:|---:|
| Serial reset scalar | 96,846 | 0 | 143,028 | 0 | 256,344 |
| Serial reset first miss | 40,731 | 65,875 | 96 | 0 | 123,172 |
| Batched scalar 1 | 97,110 | 0 | 89,810 | 0 | 203,390 |
| Batched scalar 2 | 97,110 | 0 | 113,375 | 0 | 226,955 |
| Batched scalar all | 97,110 | 0 | 209,783 | 0 | 323,363 |
| Batched seek 1 | 44,820 | 30,516 | 96 | 0 | 91,902 |
| Batched seek 2 | 44,670 | 50,121 | 96 | 0 | 111,357 |
| Batched seek all | 40,486 | 60,700 | 96 | 0 | 117,752 |
| Always omit when eligible | 42,952 | 61,272 | 96 | 9,312 | 120,790 |
| Calibrated seed 0 | 41,642 | 61,072 | 96 | 4,233 | 119,280 |
| Calibrated seed 1 | 41,354 | 60,963 | 96 | 3,149 | 118,883 |
| Calibrated maximum seed | 41,435 | 62,076 | 96 | 2,567 | 120,077 |

The disabled arm performs no speculative work. Its zero speculative
count cannot serve as the cost of the evaluator.

| Paired work comparison | Lower | Equal | Higher |
|---|---:|---:|---:|
| Batched seek 1 vs matched scalar | 490 | 104 | 0 |
| Batched seek 2 vs matched scalar | 383 | 211 | 0 |
| Batched seek all vs matched scalar | 493 | 101 | 0 |
| Batched seek 1 vs serial first miss | 404 | 25 | 165 |
| Batched seek 2 vs serial first miss | 284 | 43 | 267 |
| Batched seek all vs serial first miss | 236 | 36 | 322 |
| Always omit vs batched seek all | 339 | 177 | 78 |
| Seed 0 vs batched seek all | 337 | 176 | 81 |
| Seed 1 vs batched seek all | 263 | 272 | 59 |
| Maximum seed vs batched seek all | 201 | 341 | 52 |

The matched comparisons preserve the predicted improvement in
request counts. Serial first miss and batched singleton probes differ
in both the active set and the group pointer, so their contrast cannot
isolate either contribution. The singleton policy had the lowest
aggregate work but lost on 165 fixtures. On the full-support family
its 3,240 units exceeded serial's 2,976. Starting a batch can expose
more empty or unnecessary leading vertices before detecting support.
Conversely on the dense family singleton probes used 15,065 units
against 32,734 for serial.

Omission can save one fixed request yet select a shorter gap that
requires another action. All three seeds and always-omit used **more**
aggregate work than full exposure, despite many individual wins.
On Repeat, always-omit used 5,068 units against 3,172 for full
exposure. This agrees with the possibility of concentrated losses
in the [constant-probability proof](runtime-flow-minimax.md).
The seeds have no statistical interpretation.

## Capacity and regression checks

The serial arms admitted 4,276,606 bytes each over the IDs pass.
Every batched setting admitted 4,315,006 bytes. The additional 38,400
bytes are the sum of the 16-byte lane grants. On all 498 empty cases
the batched peak exceeded serial's by the scratch amount, up to 128
bytes here. All 96 witness cases tied on peak. The flow reservation
ends before fallback. Relative to ordinary evaluation without any
guard, batched peak was lower on 406 cases, equal on 105, and higher
on 83 with a maximum increase of 256 bytes. Peaks measure charged
payload only. No process RSS, time, HTTP or WDBench conclusions
follow. The measurements do not justify enabling any mode by default.

Focused tests also checked every two-key assignment across two
primary and three fixed postings, cuts at each work unit on an
omission fixture, exact memory refusal boundaries, cancellation,
malformed storage responses, an exhausted maximum ID and a late
witness after a partially drained tier. Development first exposed
a structural cycle between admission, graph access and scheduling,
then leaked the prior-winner field across the probe abstraction.
Separating traversal from resolution and passing one-step movement
evidence into exposure fixed both issues. The structure gate passed
with its previous allowance unchanged.

## Verification

After the [registered build and run](runtime-flow-physical-plan.md),
the complete archived observations can also be checked without a
store or the executable.

```sh
python3 -B -m bench.vldb.component_flow.physical replay
cargo +1.100.0 test --locked -p triplelight --test spill component::
```
