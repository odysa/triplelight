# When to advance a reachability helper

[Passive relay](crj-passive-relay.md) can close a demand using another
traversal's evidence. Two independent questions are whether to inspect
several pending exits and whether to fund a helper before advancing the
two principal cursors. A same-boot experiment on synthetic graphs shows
large gains for some queues and losses when helper work distracts from a
short witness. All policies remain opt-in.

## Certificates and accounting

```mermaid
flowchart LR
  subgraph Before
    A[Pending root] --> B[One unfinished posting]
    B --> C[Earlier complete search]
    C --> D[Relay or exclude]
  end
  subgraph After
    E[Pair still unresolved] --> F[Check up to W pending exits]
    F -->|Any positive path| G[Accept]
    F -->|Every exit closed against goal| H[Reject]
    F -->|Uncovered or truncated| I[Check helper prefix]
    I -->|Unresolved| J[Fund due helper steps]
    J --> K[Advance both principal cursors]
    K --> E
  end
```

A discovered pending vertex has a nonempty path from its principal.
A path from that vertex to the goal proves the cell. For a negative,
all unexpanded continuations must be excluded. They leave through the
current unfinished posting or a pending vertex in the breadth-first
queue. Each exit can use a different complete search that includes it
and omits the goal, because the reachable set of a complete search
is closed under outgoing edges. A previously discovered goal takes
precedence. A scan truncated before the last exit gives no negative
certificate. Real returns to the root are positive-length discoveries
and never create a second expansion.

The opt-in `TL_CRJ` arms isolate the following changes.

| Arm | Extra work |
|---|---|
| `meeting` | Ordinary retained paired meetings |
| `relay-meeting` | Prior proofs at an unfinished posting |
| `frontier4`, `frontier16` | Check up to four or sixteen exits |
| `assist-meeting`, `assist-quarter` | Fund the first non-seed neighbor on every exposure or every fourth |
| `guarded`, `guarded4`, `guarded16` | Check four exits and fund every first, fourth or sixteenth exposure |

A helper has a timer per role, shared across pivots. A round gives at
most two live helper exposures. Let `R` be principal rounds, `E`
exposures, `k` the funding interval, `A` paid helper events and `D`
the distinct principal roles. At most one neighbor can become the
helper for a given role. Each timer retains at most `k−1` unpaid
exposures. Consequently

```text
0 ≤ E − kA ≤ (k − 1)D,     E ≤ 2R,     events = 2R + A.
```

The last equality counts private neighbor deliveries and list ends.
The verifier checks each batch and compares every work counter except
clocks across interfaces. A diagnostic can open extra roles, so principal
counts are recovered from paired meeting on the same demand. These
identities describe the observed schedule. An offline optimizer permitted
to advance arbitrary helper roots has a larger proof family than the
two-endpoint prefix cut. We make no competitive claim against that
stronger comparator.

## Same-boot evidence

The [campaign](../bench/results/crj-frontier-helpers/) retains every
attempt. Its baseline named `main` is historical commit
`adf1826bb29dd4ffcf7e0fd0198b901e267dfd56` (#467). All other arms use
`7d456ca5bd6c2421136f30ee3a35fc0224905c5d`, including the ordinary
`disabled` control. Interpret the changes below within this second
binary. The pinned baseline cannot establish a gain over current main.

Both HTTP and embedded Rust used four Rayon threads, a 128 MiB database
cache, a 256 MiB query cap and a 10 s timeout. There were 3,630 diagnostic
requests and 8,184 warmups followed by 24,552 measured requests. All
36,366 matched the typed multiset from an independently regenerated
one-sided graph closure. There were no timeouts. Diagnostics cover
tiny, training, held, residual and assistance cases. Timing covers only
the last three. These are warm serial trials. The campaign did not
reset OS caches, test concurrent service, isolate CPU affinity or
measure ingestion.

Each timing block runs a rotated order and its reverse in fresh
workers. Each worker warms the suite once and times it three times.
Take the median of six observations per query and block, then the
median over the two blocks. Give every query equal weight in the
geometric mean of baseline time divided by treatment time. Quantiles
pool all measured requests. Serial throughput uses observed wall time.

| Panel | Interface | Meeting → guarded events | Ratio | Faster cases | p99 ms | Serial requests/s |
|---|---|---:|---:|---:|---:|---:|
| Held | Embedded | 149,682 → 153,345 | 1.005 | 30/54 | 188.579 → 187.964 | 224.6 → 220.7 |
| Held | HTTP | 149,682 → 153,345 | 0.975 | 19/54 | 188.667 → 187.568 | 202.8 → 199.9 |
| Residual | Embedded | 355,506 → 9,672 | 3.280 | 12/12 | 17.932 → 1.912 | 254.0 → 1,671.7 |
| Residual | HTTP | 355,506 → 9,672 | 2.231 | 11/12 | 20.299 → 3.282 | 211.2 → 846.6 |
| Assistance | Embedded | 15,238 → 13,537 | 1.049 | 13/27 | 1.690 → 2.313 | 3,189.3 → 2,894.2 |
| Assistance | HTTP | 15,238 → 13,537 | 1.005 | 15/27 | 3.065 → 3.444 | 1,217.3 → 1,215.1 |

Event totals are one diagnostic pass per surface. The [summary](../bench/results/crj-frontier-helpers/summary.json)
also records p50, p95, each worker's peak RSS maximum, per-query times
and each block's baseline comparison. The [effects](../bench/results/crj-frontier-helpers/effects.json)
retain all individual latency losses, aggregate event counts, auxiliary
roles, tracked peak memory and each signed change in event work.

## Does combining the two ideas help?

On the residual panel, four exits alone use 76,290 events. Helpers
alone use 79,827. Combining them uses 9,672. Yet selecting the cheaper
standalone strategy **separately per query** would cost 8,418 events.
The combination ties this retrospective choice on three queries and
exceeds it on nine. The aggregate gain mainly reflects complementarity
across cases. This retrospective selector is an evaluation reference
and has no online implementation in these trials.

On the held panel the combination beats that same reference on six
cases and loses on fifteen. On assistance it wins none, ties fifteen
and loses twelve. The cost of `helper-width-1-512` is particularly
visible. Embedded latency is 3.04 times the meeting baseline and HTTP
latency is 1.34 times that baseline. The larger per-worker RSS maximum
on the HTTP assistance panel also increases from 58,256 to 60,608 KiB.
The two blocks of the held embedded comparison point in opposite
directions, with ratios 0.972 and 1.035. No default change is justified.

## Reproduction

Build `triplelight` with `cargo build --locked --release --features server
--bin triplelight` in each pinned checkout, and `wdbench-ids` with
`cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml
--features spool --bin wdbench-ids`. Place each pair in a separate
directory. For an exact driver snapshot use `bench/vldb` from the
candidate revision with the following Linux script from this release.
Use an unused scratch path.

```sh
bash bench/vldb/crj/frontier_helpers.sh "$base" "$candidate" "$scratch"
```

The [provenance ledger](../bench/results/crj-frontier-helpers/provenance.json)
pins source revisions, input archive fingerprints, the recorded boot
hash and all sixteen trial receipts. Offline replay reads the published
receipts and regenerated fixtures without contacting a VM.

```sh
root=bench/results/crj-frontier-helpers
python3 -B bench/vldb/crj/replay_campaign.py "$root" > summary.json
cmp "$root/summary.json" summary.json
python3 -B bench/vldb/crj/helper_effects.py "$root" > effects.json
cmp "$root/effects.json" effects.json
python3 -B -m unittest discover -s bench/vldb/crj -p test_helper_effects.py
```
