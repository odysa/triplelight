# When can another root settle a reachability demand?

A completed or partially explored path can justify a decision without
reading another posting. The effect depends on which roots the stream
has already opened. In a same-boot experiment, adding relay to ordinary
meeting improved geometric mean latency by 2.59× in embedded Rust and
1.99× over HTTP on twelve deliberately favorable and adverse cases.
Across the 54 held-out cases it changed **zero traversal events**.

## Decision rule

```mermaid
flowchart LR
  subgraph Before
    A[Goal check] --> B[Meeting or exhaustion] --> C[Next pair of events]
  end
  subgraph After
    D[Goal check] --> E[Meeting or exhaustion] --> F[At pivot or list boundary]
    F --> G{Known path through pending root?}
    G -->|Yes| H[Accept]
    G -->|No| I{Only expansion covered by exhausted root excluding goal?}
    I -->|Yes| J[Reject]
    I -->|No| K[Next pair of events]
  end
```

For a positive decision, an actual arrival at `u` followed by a known
nonempty path from `u` to the goal gives a nonempty path. The reverse
case uses the same argument in the transposed graph. For a negative
decision, discard all direct hits first. All continuations of the last
pending expansion stay in the reached region of an exhausted root
covering that expansion. If the region omits the goal, the search fails.
A second pending expansion would invalidate the argument. The
`pending-branch` family exercises exactly this hazard. Nullable identity
checks still precede these tests. No speculative partial bag escapes.

The closure policy checks a remembered closed region. Relay also looks
up the current expansion in the opened-root directory. An unfinished
search there can certify a positive, while a negative requires exhaustion.
The new arms never advance a helper. They are opt-in via `TL_CRJ` with
`closure-paired`, `closure-meeting`, `relay-paired` or `relay-meeting`.
The [oracle analysis](crj-posting-oracle.md) distinguishes fixed
two-prefix charging from a comparator allowed to choose helper proofs.
The [real query ledger](crj-posting-relay.md) covers ten WDBench queries.

## Same-boot comparisons

The [control](https://github.com/odysa/triplelight/commit/adf1826bb29dd4ffcf7e0fd0198b901e267dfd56)
and [candidate](https://github.com/odysa/triplelight/commit/b09ac5f90380ad13d1e87045fc55317ba410835f)
ran on one four-vCPU GCP N2 high-memory host, boot
`9384d36d-f88a-4864-9529-5b2fd12be749`. We used four Rayon threads,
a 256 MiB query limit, 128 MiB cache and ten-second timeout. All
31,020 attempts completed with matching typed bags, including 3,180
diagnostics across six suites. The generator derives the answer from
the fixture graph. The two timed blocks reverse the order of policies.
Each visit includes one warmup and three measured calls per query.
OS pages were uncontrolled. These warm synthetic results do not measure
cold reads, saturation, ingestion or full WDBench performance.

Each cell gives the geometric mean of per-query median time ratios,
control divided by relay. All arms below use meeting. The arena control
adds shared postings and a closed-region proof. Moving between arena
and relay therefore changes both the proof rule and storage.

| Suite | Queries | Rust meeting | HTTP meeting | Rust closure | HTTP closure | Rust arena | HTTP arena |
|---|---:|---:|---:|---:|---:|---:|---:|
| Held | 54 | 1.019 | 1.000 | 1.001 | 0.983 | 1.078 | 0.989 |
| Tails | 15 | 2.075 | 1.633 | 0.980 | 0.991 | 1.118 | 1.058 |
| Tradeoff | 6 | 1.074 | 0.987 | 0.913 | 0.997 | 0.935 | 0.941 |
| Residuals | 12 | 2.592 | 1.990 | 2.525 | 1.826 | 1.746 | 1.393 |

### Which proof paid for the change?

| Suite | Meeting events | Closure events | Relay events | Relay negatives | Relay positives | Arena events | Arena seeks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Held | 149,682 | 149,682 | 149,682 | 0 | 0 | 149,679 | 11,022 |
| Tails | 285,264 | 76,296 | 76,296 | 660 | 0 | 76,296 | 76,296 |
| Tradeoff | 38,720 | 37,388 | 37,388 | 666 | 0 | 27,262 | 5,388 |
| Residuals | 355,506 | 320,226 | 76,458 | 84 | 504 | 168,774 | 8,250 |

One diagnostic visit per interface produced identical operation counts.
Closure explains the entire tails reduction. The extra lookup made all
six embedded tradeoff cases slower than closure. On residuals the
initial failed request at a hub can establish a useful region for later
roots. Removing that request made all three unprimed Rust cases slower
than meeting. On HTTP both primed size-eight cases also regressed.
The [effects ledger](../bench/results/crj-passive-relay/effects.json)
retains every loss by case, including comparisons with the frozen main.

On residuals the arena used fewer seeks than relay. On the embedded
diagnostic pass the arena spent 2.03 ms in probes and 19.46 ms in
scheduler work, versus 5.65 and 9.67 ms with relay. Even a cheap cached
posting still has to be delivered. Correspondingly, HTTP relay had
higher serial throughput but a worse p99 than the arena on this fixture.
Two blocks are too few to resolve small effects or draw tail guarantees.

## Reproduction

Follow the [locked build procedure](crj-adaptive-postings.md) at the
two pinned revisions. Set `BASE` and `CANDIDATE` to their binary
directories and `NEW` to a fresh scratch directory. The first two
checks replay the [archive](../bench/results/crj-passive-relay) offline.

```bash
set -eo pipefail
d=bench/vldb/crj
r=bench/results/crj-passive-relay
python3 -B "$d/replay_campaign.py" "$r" | cmp - "$r/summary.json"
python3 -B "$d/relay_effects.py" "$r" | cmp - "$r/effects.json"
bash "$d/passive_relay.sh" "$BASE" "$CANDIDATE" "$NEW"
```

## Latency, serial throughput and memory

Latency is in milliseconds, throughput is successful calls per second
of summed client wall time and RSS is the largest worker high-water mark
in MiB. Percentiles pool measured attempts within each suite and policy.
The archive includes all ten arms, including the paired controls.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.365 | 29.918 | 332.193 | 83.2 | 27.5 |
| held | Rust | meeting | 0.212 | 3.904 | 174.996 | 234.5 | 31.1 |
| held | Rust | closure-meeting | 0.217 | 3.852 | 171.344 | 241.3 | 31.2 |
| held | Rust | relay-meeting | 0.210 | 3.871 | 173.572 | 239.4 | 31.3 |
| held | Rust | arena-seal-meeting | 0.224 | 3.843 | 175.214 | 240.5 | 31.2 |
| held | HTTP | main | 0.892 | 30.963 | 352.545 | 76.5 | 81.2 |
| held | HTTP | meeting | 0.716 | 5.396 | 168.368 | 219.1 | 86.2 |
| held | HTTP | closure-meeting | 0.701 | 5.310 | 169.243 | 218.0 | 86.3 |
| held | HTTP | relay-meeting | 0.704 | 5.833 | 168.425 | 217.0 | 86.4 |
| held | HTTP | arena-seal-meeting | 0.719 | 5.376 | 170.179 | 219.7 | 84.7 |
| tails | Rust | main | 0.366 | 9.609 | 10.155 | 444.9 | 21.5 |
| tails | Rust | meeting | 0.555 | 8.301 | 8.749 | 401.4 | 33.1 |
| tails | Rust | closure-meeting | 0.187 | 7.844 | 9.389 | 1005.5 | 33.1 |
| tails | Rust | relay-meeting | 0.178 | 8.174 | 9.650 | 977.3 | 33.1 |
| tails | Rust | arena-seal-meeting | 0.209 | 10.164 | 11.230 | 844.8 | 33.2 |
| tails | HTTP | main | 0.936 | 10.693 | 11.623 | 361.9 | 53.2 |
| tails | HTTP | meeting | 1.013 | 9.856 | 11.744 | 312.5 | 89.8 |
| tails | HTTP | closure-meeting | 0.850 | 9.679 | 10.801 | 641.4 | 71.4 |
| tails | HTTP | relay-meeting | 0.828 | 9.849 | 10.259 | 639.7 | 71.7 |
| tails | HTTP | arena-seal-meeting | 0.842 | 11.753 | 12.700 | 574.6 | 77.5 |
| tradeoff | Rust | main | 0.339 | 10.851 | 11.138 | 420.9 | 16.9 |
| tradeoff | Rust | meeting | 0.448 | 8.458 | 17.574 | 528.1 | 18.6 |
| tradeoff | Rust | closure-meeting | 0.426 | 2.817 | 2.851 | 874.7 | 18.6 |
| tradeoff | Rust | relay-meeting | 0.466 | 3.021 | 3.240 | 807.2 | 18.6 |
| tradeoff | Rust | arena-seal-meeting | 0.451 | 2.051 | 2.112 | 997.7 | 14.6 |
| tradeoff | HTTP | main | 1.263 | 11.362 | 12.762 | 338.6 | 39.1 |
| tradeoff | HTTP | meeting | 1.241 | 3.881 | 3.964 | 523.7 | 59.4 |
| tradeoff | HTTP | closure-meeting | 1.255 | 3.904 | 4.144 | 515.3 | 59.2 |
| tradeoff | HTTP | relay-meeting | 1.249 | 4.036 | 4.123 | 507.0 | 59.4 |
| tradeoff | HTTP | arena-seal-meeting | 1.236 | 3.354 | 3.457 | 572.7 | 59.3 |
| residuals | Rust | main | 0.705 | 26.253 | 26.925 | 158.1 | 21.3 |
| residuals | Rust | meeting | 0.622 | 17.287 | 17.892 | 257.2 | 35.2 |
| residuals | Rust | closure-meeting | 0.614 | 13.553 | 14.117 | 276.4 | 33.2 |
| residuals | Rust | relay-meeting | 0.236 | 8.017 | 8.493 | 822.1 | 27.1 |
| residuals | Rust | arena-seal-meeting | 0.418 | 6.764 | 6.899 | 522.2 | 31.2 |
| residuals | HTTP | main | 1.258 | 27.511 | 27.981 | 146.0 | 43.3 |
| residuals | HTTP | meeting | 1.171 | 18.992 | 22.016 | 198.9 | 101.5 |
| residuals | HTTP | closure-meeting | 1.115 | 14.519 | 14.886 | 232.8 | 89.6 |
| residuals | HTTP | relay-meeting | 0.941 | 9.933 | 13.338 | 521.8 | 77.5 |
| residuals | HTTP | arena-seal-meeting | 1.000 | 7.672 | 9.101 | 380.7 | 85.5 |
