# WDBench projection and spill diagnostics

The [registered design](runtime-real-plan.md) covered 2,658 original
SELECTs. Every one passes a structural exclusion proof for this
specific blocking join. Zero original requests are credited to the
spill changes. The measured subset used four unmodified requests
and eight algebraically equivalent projected siblings. The latter
make the operator reachable. This is a separate derived workload.

The [public receipt](../bench/results/runtime-accounting/stream/real-public.json)
retains all 544 status records and commitments, 20 pooled cells,
paired comparisons and process measurements. The worker revision was
`ffa351b9088ead6f4fec81ef30e25383bcac90f6` and the controller was
`dc7cbc15807a0bfcc07f2b739481a64b49333de4`. Both refer to the same
Rust worker and library sources. The read-only manifest matched
before and after close. This is a shared-host embedded diagnostic on
the 1,253,567,798-triple mapped base. No HTTP, cache-reset, isolated
speedup or throughput inference follows.

## Selection and equivalence

Of the 52 exact two-pattern requests with one shared subject, nine
exceeded the independent row cap. The remaining 43 had matching
answer bags in both Jena archives and a separate physical prefix
verifier. Excluding 14 above the input allowance and five with an
empty input left three empty-answer, five small and sixteen other
active pairs. The four deterministic representatives cover one
empty-answer case, one small case and both skew extremes in the
active group. Their original and two projected forms share a typed
bag oracle because each projection retains the sole variable and
preserves multiplicity. Each successful call was checked against
that independent oracle.

The six automatic quotas were 1, 4, 8, 16, 32 and 64 MiB. Forced
diagnostics used a zero spill-row threshold at 64 MiB on the
projected siblings only. Legacy is the unmodified spill strategy.
Stream adds smaller-side probing and scratch reuse. Packed adds
inline-aware runs, gated retention and staged growth. Observed
uses the marginal-price checkpoint experiment. These comparisons
combine several changes. Refer to the [single-switch studies](runtime-policies.md)
for attribution.

## Observations

**448 of 544 calls returned independently verified typed bags.**
All 96 other calls hit the memory limit without a partial response.
No timeout, cancellation, other error, discrepancy, unclosed file,
ledger saturation or cleanup failure occurred. Counts and the ordered
activation digest matched the forecast exactly.

| Regime | Attempts | Verified | Memory limit | Calls with writes |
|---|---:|---:|---:|---:|
| Unchanged originals | 96 | 96 | 0 | 0 |
| Automatic projected siblings | 384 | 288 | 96 | 48 |
| Forced projected siblings | 64 | 64 | 0 | 64 |

The remaining 240 automatic projected calls succeeded without
writing. All **96 memory failures preceded any scratch write**.
Of those, 64 had a recorded reservation refusal and 32 had none.
A direct limit check can fail before requesting a reservation. No
candidate recovered or lost a completed answer against legacy in
any paired cell. The pressure that mattered for completion arrived
before the measured spill changes could help.

**Scratch reductions were real but narrow.** For the automatic
projected panel in each interface, legacy and stream wrote between
30,656 and 30,720 KiB. Both inline-aware candidates wrote between
19,136 and 19,200 KiB. The forced ranges were 24,384–24,448 KiB and
15,232–15,296 KiB respectively. All four comparisons save more than
37% of logical file bytes even at the least favorable bin endpoints.
These are operator scratch bytes, with no inference about filesystem
write amplification or persistent bytes per triple.

All 56 writing calls in the packed and observed arms recorded a
packed-index fallback and none a selection. No trial, rewind or
checkpoint price evaluation occurred. The trace provides no evidence
of an advantage from retaining a compressed build or pricing a
checkpoint. Small differences in allocator totals or clocks between
these policies cannot establish that either mechanism ran.

**Reservation peaks missed a known live payload.** On 98 of the
112 writing calls the recorded peak was smaller than the combined
used payload of both inputs at entry. That includes 14 of 28 legacy
calls and all 84 calls using smaller-side streaming. None of the
112 input floors alone exceeded its quota. A recorded peak decrease
therefore cannot establish a decrease in maximum live heap bytes,
nor does the floor prove a quota violation. The unchanged originals
reported zero reserved bytes despite returning answers. They also
demonstrate the difference between the operator ledger and process
memory. Accounting for retained vectors across projection boundaries
is a higher-priority follow-up than another checkpoint-price change.

The worker was one Darwin arm64 process. Its `wait4` maximum RSS was
**1,484,488,704 bytes** with 118,395 minor faults and zero major
faults. Startup took 1.073 seconds, shutdown 0.202 seconds and the
whole session 23.725 seconds including supervisor waits. There was
one clean exit. These figures include storage mapping, the shared
1,024 MiB cache allowance and all 544 calls. No peak can be assigned
to one request. Zero major faults does not prove a warm start.

The slowest unchanged owned legacy call reached a 458,276 µs query
clock, recorded at p99 in its 24-call cell. Neither comparison arm
could use this spill join on an original. The magnitude of this
uncontrolled tail is a reason to keep shared-host clocks diagnostic.
There is no case for changing the default from these measurements.

## Reading the pooled cells

**Wrote** counts calls with positive logical scratch-file writes.
Every such call had materialized both unary vectors at join entry.
A row needs at least a 24-byte header and one 8-byte ID here.
**Below floor** counts those calls whose recorded peak reservation
was smaller than the two inputs' used payload of `32(L+R)` bytes.
**Floor above quota** compares the same input floor to the query
quota. These checks expose the ledger's coverage limits. They
exclude allocator overhead, spare capacity and shared pages.

Resource columns sum over all attempts, including failures. Sums are
reported as half-open ranges in 64 KiB bins and exact zeros. A sum of
separate request peaks cannot estimate simultaneous residency.
Positive totals with fewer than three contributing shapes are withheld.
Paired comparisons match every label other than policy, retaining both
orientations. Peak changes use only pairs with two successful outcomes.

Each clock cell gives **n · p50/p95/p99** in microseconds, with
nearest-rank quantiles. Supervisor time includes every exchange.
Query and whole-body clocks require success. Both first-row clocks
also require a nonempty answer. The first API row is available at
return of the fully materialized result. The first binding clock
observes the chunk containing the first complete JSON binding in a
local writer. Owned serialization forms one string before writing
it. No clock includes network transport. Denominators below three
contributing shapes suppress quantiles. Policy and quota order followed
the frozen hash permutation inside one cache-sharing process.

### Outcomes and summed query peaks

| Regime | Mode | Policy | OK / tried | Wrote | Below floor | Floor above quota | Sum of peaks (KiB) | Scratch writes (KiB) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| original | ids | legacy | 24 / 24 | 0 | 0 | 0 | 0 | 0 |
| original | ids | observed | 24 / 24 | 0 | 0 | 0 | 0 | 0 |
| original | owned | legacy | 24 / 24 | 0 | 0 | 0 | 0 | 0 |
| original | owned | observed | 24 / 24 | 0 | 0 | 0 | 0 | 0 |
| projected | ids | legacy | 36 / 48 | 6 | 3 | 0 | [136,576, 136,640) | [30,656, 30,720) |
| projected | ids | stream | 36 / 48 | 6 | 6 | 0 | [110,656, 110,720) | [30,656, 30,720) |
| projected | ids | packed | 36 / 48 | 6 | 6 | 0 | [107,648, 107,712) | [19,136, 19,200) |
| projected | ids | observed | 36 / 48 | 6 | 6 | 0 | [107,584, 107,648) | [19,136, 19,200) |
| projected | owned | legacy | 36 / 48 | 6 | 3 | 0 | [136,576, 136,640) | [30,656, 30,720) |
| projected | owned | stream | 36 / 48 | 6 | 6 | 0 | [110,656, 110,720) | [30,656, 30,720) |
| projected | owned | packed | 36 / 48 | 6 | 6 | 0 | [107,584, 107,648) | [19,136, 19,200) |
| projected | owned | observed | 36 / 48 | 6 | 6 | 0 | [107,584, 107,648) | [19,136, 19,200) |
| forced | ids | legacy | 8 / 8 | 8 | 4 | 0 | [47,360, 47,424) | [24,384, 24,448) |
| forced | ids | stream | 8 / 8 | 8 | 8 | 0 | [17,600, 17,664) | [24,384, 24,448) |
| forced | ids | packed | 8 / 8 | 8 | 8 | 0 | [15,552, 15,616) | [15,232, 15,296) |
| forced | ids | observed | 8 / 8 | 8 | 8 | 0 | [15,552, 15,616) | [15,232, 15,296) |
| forced | owned | legacy | 8 / 8 | 8 | 4 | 0 | [47,360, 47,424) | [24,384, 24,448) |
| forced | owned | stream | 8 / 8 | 8 | 8 | 0 | [17,600, 17,664) | [24,384, 24,448) |
| forced | owned | packed | 8 / 8 | 8 | 8 | 0 | [15,552, 15,616) | [15,232, 15,296) |
| forced | owned | observed | 8 / 8 | 8 | 8 | 0 | [15,552, 15,616) | [15,232, 15,296) |

### Paired with legacy

| Regime | Mode | Policy | Paired | Recovered | Lost | Common OK | Lower peak | Equal peak | Higher peak |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | ids | observed | 24 | 0 | 0 | 24 | 0 | 24 | 0 |
| original | owned | observed | 24 | 0 | 0 | 24 | 0 | 24 | 0 |
| projected | ids | stream | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| projected | ids | packed | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| projected | ids | observed | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| projected | owned | stream | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| projected | owned | packed | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| projected | owned | observed | 48 | 0 | 0 | 36 | 6 | 30 | 0 |
| forced | ids | stream | 8 | 0 | 0 | 8 | 8 | 0 | 0 |
| forced | ids | packed | 8 | 0 | 0 | 8 | 8 | 0 | 0 |
| forced | ids | observed | 8 | 0 | 0 | 8 | 8 | 0 | 0 |
| forced | owned | stream | 8 | 0 | 0 | 8 | 8 | 0 | 0 |
| forced | owned | packed | 8 | 0 | 0 | 8 | 8 | 0 | 0 |
| forced | owned | observed | 8 | 0 | 0 | 8 | 8 | 0 | 0 |

### Diagnostic clocks in microseconds

| Regime | Mode | Policy | Query | First API row | First JSON binding | Whole body | Supervisor |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| original | ids | legacy | 24 · 86/2,751/2,785 | 18 · 93/2,785/2,785 | 18 · 148/4,640/4,640 | 24 · 132/12,110/12,230 | 24 · 166/13,391/13,536 |
| original | ids | observed | 24 · 83/2,741/2,750 | 18 · 109/2,750/2,750 | 18 · 148/4,599/4,599 | 24 · 119/12,049/12,172 | 24 · 156/13,234/13,473 |
| original | owned | legacy | 24 · 124/12,596/458,276 | 18 · 186/458,276/458,276 | 18 · 191/476,432/476,432 | 24 · 129/13,831/476,433 | 24 · 158/16,271/478,905 |
| original | owned | observed | 24 · 115/12,987/12,995 | 18 · 178/12,995/12,995 | 18 · 184/14,219/14,219 | 24 · 120/14,110/14,220 | 24 · 180/16,382/16,464 |
| projected | ids | legacy | 36 · 1,568/65,076/65,086 | 26 · 5,920/65,076/65,086 | 26 · 5,967/66,761/66,768 | 36 · 1,570/74,347/74,539 | 48 · 1,601/72,950/75,630 |
| projected | ids | stream | 36 · 1,569/46,064/49,119 | 26 · 6,388/46,064/49,119 | 26 · 6,427/47,652/50,764 | 36 · 1,569/54,993/58,210 | 48 · 1,593/50,777/59,515 |
| projected | ids | packed | 36 · 1,518/47,942/50,467 | 26 · 5,992/47,942/50,467 | 26 · 6,019/49,719/52,171 | 36 · 1,519/57,242/59,939 | 48 · 1,542/56,953/61,315 |
| projected | ids | observed | 36 · 1,550/50,917/56,555 | 26 · 6,055/50,917/56,555 | 26 · 6,089/52,628/58,214 | 36 · 1,551/60,233/65,795 | 48 · 1,578/59,301/67,236 |
| projected | owned | legacy | 36 · 1,611/72,247/82,529 | 26 · 6,789/72,247/82,529 | 26 · 6,795/73,489/83,835 | 36 · 1,613/73,489/83,835 | 48 · 1,676/71,252/86,134 |
| projected | owned | stream | 36 · 1,556/54,854/67,460 | 26 · 6,598/54,854/67,460 | 26 · 6,607/56,111/73,626 | 36 · 1,557/56,112/73,626 | 48 · 1,589/56,664/76,041 |
| projected | owned | packed | 36 · 1,522/60,173/61,707 | 26 · 6,631/60,173/61,707 | 26 · 6,638/61,291/62,868 | 36 · 1,522/61,291/62,868 | 48 · 1,543/61,332/64,861 |
| projected | owned | observed | 36 · 1,595/60,712/63,855 | 26 · 6,274/60,712/63,855 | 26 · 6,280/61,911/65,075 | 36 · 1,596/61,912/65,075 | 48 · 1,709/61,463/68,090 |
| forced | ids | legacy | 8 · 5,870/65,944/65,944 | 6 · 20,798/65,944/65,944 | 6 · 20,847/67,467/67,467 | 8 · 5,874/74,965/74,965 | 8 · 5,969/75,996/75,996 |
| forced | ids | stream | 8 · 4,305/43,683/43,683 | 6 · 18,620/43,683/43,683 | 6 · 18,667/49,904/49,904 | 8 · 4,308/73,856/73,856 | 8 · 4,353/74,926/74,926 |
| forced | ids | packed | 8 · 4,378/49,441/49,441 | 6 · 22,740/49,441/49,441 | 6 · 22,792/51,051/51,051 | 8 · 4,382/58,589/58,589 | 8 · 4,449/59,817/59,817 |
| forced | ids | observed | 8 · 4,930/54,207/54,207 | 6 · 23,085/54,207/54,207 | 6 · 23,133/55,867/55,867 | 8 · 4,933/63,185/63,185 | 8 · 4,995/64,219/64,219 |
| forced | owned | legacy | 8 · 5,874/83,504/83,504 | 6 · 21,513/83,504/83,504 | 6 · 21,521/84,800/84,800 | 8 · 5,878/84,800/84,800 | 8 · 5,972/87,276/87,276 |
| forced | owned | stream | 8 · 3,998/55,654/55,654 | 6 · 17,904/55,654/55,654 | 6 · 17,911/56,922/56,922 | 8 · 4,001/56,922/56,922 | 8 · 4,056/59,227/59,227 |
| forced | owned | packed | 8 · 5,387/62,650/62,650 | 6 · 22,268/62,650/62,650 | 6 · 22,275/63,858/63,858 | 8 · 5,390/63,858/63,858 | 8 · 5,439/66,244/66,244 |
| forced | owned | observed | 8 · 4,237/61,838/61,838 | 6 · 22,933/61,838/61,838 | 6 · 22,941/63,027/63,027 | 8 · 4,240/63,027/63,027 | 8 · 4,293/65,366/65,366 |

## Reproduction

The evidence checker needs only the published artifacts. Run from
the repository root in a clean checkout.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
python3 -B -m unittest bench.vldb.spill.test_selection
python3 -B -m bench.vldb.spill.publication verify "$root/real-plan.json" "$root/real-public.json"
```

To repeat the experiment, use the [pinned corpus](../bench/vldb/wdbench/prepare.py)
in `SOURCE` and the mapped read-only base in `BASE`, both absolute paths. Choose a private
local volume and an absolute Unix-seconds deadline in `STOP`. The
first step with `--store` reconstructs the roster outside the session.
The capture check keeps the actual new clocks, file bytes and status
counts. Random hash partitioning and host conditions can change them.

```sh
set -eo pipefail
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/worker" ffa351b9088ead6f4fec81ef30e25383bcac90f6
export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
worker="$tmp/target/release/wdbench-spill"
(
    cd "$tmp/worker"
    cargo +1.100.0 build --locked --release \
        --manifest-path bench/vldb/wdbench/Cargo.toml \
        --features spill-probe --bin wdbench-spill
)
git worktree remove "$tmp/worker"
git worktree add --detach "$tmp/controller" dc7cbc15807a0bfcc07f2b739481a64b49333de4
(
    cd "$tmp/controller"
    root=bench/results/runtime-accounting/stream
    python3 -B -m bench.vldb.spill.selection "$worker" "$SOURCE" --store "$BASE" |
        cmp - "$root/real-plan.json"
    nice -n 15 python3 -B -m bench.vldb.spill.driver \
        "$worker" "$SOURCE" "$BASE" "$root/real-plan.json" "$tmp/run" \
        --worker ffa351b9088ead6f4fec81ef30e25383bcac90f6 --stop "$STOP"
    python3 -B -m bench.vldb.spill.publication derive "$root/real-plan.json" \
        "$tmp/run/private.json.gz" "$worker" "$SOURCE" --store "$BASE" > "$tmp/public.json"
    python3 -B -m bench.vldb.spill.publication verify "$root/real-plan.json" "$tmp/public.json"
    python3 -B -m bench.vldb.spill.publication open "$root/real-plan.json" \
        "$tmp/public.json" "$tmp/run/private.json.gz"
)
git worktree remove "$tmp/controller"
```

Keep the entire run directory private. Only the derived pooled
report is intended for publication.
A stop leaves all attempted labels in the journal and the complete
schedule still identifies every unattempted request. A partial
session cannot pass the complete-capture verifier.
