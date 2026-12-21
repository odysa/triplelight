# A price bound on grouped-read planning memory

[Grouped reads](../bench/vldb/packed_multi.md) combine disjoint
requests into positional reads of up to 256 KiB. The existing opt-in
policy labels are `TL_PACKED_FETCH=exact`, `twice` and `quad`.
They minimize *bytes + c × calls*, breaking ties toward fewer calls.
This change adds `TL_PACKED_FETCH_FRONTIER=bounded` to limit the
number of queue slots reserved for that calculation. Setting the
new variable alone does not activate grouped reads. An unrecognized
explicit value declines grouping. Both controls are process-wide.

The [implementation](../crates/triplelight-storage/src/disk_index/reader/fetch.rs)
retains the same price, requested windows, read cap, validation and
callbacks. It changes no store format. Selection still limits batches
to 2,048 requested frames. Other batches use the existing reader.

```mermaid
flowchart LR
  subgraph Before
    A[Validate and price n frames] --> B[Reserve n candidates]
    B --> C[Lexicographic prefix optimization]
    C --> D[Read chosen groups]
  end
  subgraph After
    V[Same validation and price c] --> S[Reserve min of n and c + 2]
    S --> O[Same lexicographic prefix optimization]
    O --> R[Read chosen groups]
    S -->|Reservation fails| F[Fall back before issuing reads]
    O -->|Would exceed bound| F
  end
```

## Why two extra slots suffice

For required frames numbered from 1 let $[s_i,e_i)$ be the requested
byte intervals in nondecreasing order, with $s_{i+1}\ge e_i$.
Let $D_t$ be the best weighted score through $t$ and $N_t$ its
number of calls, with $D_0=N_0=0$. The last call starts at the
eligible rank $j$ minimizing

$$
(g_j,N_{j-1})=(D_{j-1}-s_j,N_{j-1}).
$$

Eligibility means $e_t-s_j$ fits the cap. The last call adds
$e_t+c$ to the first component and one to the second. A newer start
with an equal or lower key dominates the older one because it stays
eligible at least as long. The queue removes dominated starts from
the back, appends the new start, then expires overlong starts from
the front.

Winning starts never go backwards. Since $N_t=N_{j-1}+1$ for that
winning start, induction gives nondecreasing $N_t$. Let $h$ be the
winning front immediately before inserting frame $i$. All surviving
call counts lie between $N_{h-1}$ and $N_{i-1}=N_{h-1}+1$. Any
surviving $k>h$ has $g_k\le g_h+c$ because a single call can cover
from $h$ through $k-1$, with $e_{k-1}\le s_k$. The new score is

$$
g_i=g_h+c-(s_i-e_{i-1})\le g_h+c.
$$

If the new key has lower scalar score than $g_h$, it empties the old
queue. Otherwise the survivors and new key remain in one integer
band of width $c$. There are at most $c+1$ distinct scalar values.
A repeated scalar requires an increase in the call count, which can
happen at most once in the whole queue. This proves the **$c+2$
bound even before expiry**. The first frame is immediate.

The additive two is necessary for this queue rule. For unit frames
at descending gaps $c,c-1,\ldots,0$ with a large enough cap, the
first start remains optimal. Translating the origin to zero, the keys
are $(0,0),(0,1),(1,1),\ldots,(c,1)$. The transient peak also occurs
if the cap is one byte shorter than the final span. This argument
concerns the particular queue, without a lower bound on memory for
other algorithms.

## Evidence and scope

The pinned control is `ed33705aefcbf06dd5332fd5cf146186be2130e9`,
with the fetch module unchanged from
[#518](https://github.com/odysa/triplelight/pull/518). Its source
SHA-256 is `1c93e5a9246dc14bd2cd97b393ff74e4d0bd32b213a0d53f7037d27e2e7ee8e1`.
The narrow implementation compares historical and bounded
reservations in the same binary. Each of 24,552 short plans checks
both the entire predecessor and cut vectors against the original
queue and the objective against every legal cut set. Offset origins
include values near the 64-bit limit. Tests also exercise the tied
construction, arithmetic refusal, skipped and requested corruption,
short reads and interrupted callbacks.

A full-size synthetic test supplies 3,072 frame payloads of sizes
$27+(37i\bmod257)$ bytes for zero-based $i$, choosing the first two
out of every three. Each plan sees the same 2,048 requests totaling
317,452 bytes. The test checks every callback byte, rank and group
boundary between modes. These are synthetic byte buffers, independent
of the smaller V5 integrity test using an actual index file.

| Policy | Price | Allocated candidates requested | Candidate bytes requested | Payload calls | Bytes read |
|---|---:|---:|---:|---:|---:|
| Exact | 0 | 2,048 → 2 | 98,304 → 96 | 1,024 | 317,452 |
| Twice | 310 | 2,048 → 312 | 98,304 → 14,976 | 2 | 475,613 |
| Quad | 930 | 2,048 → 932 | 98,304 → 44,736 | 2 | 475,613 |

Sizes use a 48-byte entry on the tested Darwin arm64 build. At
prices of at least $n-2$ the reservation is unchanged. The reader
still allocates its per-request frame records and the later 256 KiB
read buffer. The queue is dropped **before** that buffer is allocated.
A lower reservation can reduce allocator traffic without reducing
peak live bytes. No RSS, allocator rounding, latency or throughput
improvement is inferred. The old byte allowances and admission
budget remain in place.

For context, the [published grouping ledger](../bench/results/vldb-packed-controls/README.md)
reports 212 eligible batches with 41,518 requested frames across
30 completed WDBench cases per interface and enabled projection arm.
For exact mode the old reservation total would be 41,518 slots and
the new total **at most** 424 slots, whichever interface is chosen.
This is an arithmetic projection on existing work counts. Batches
occur at different times. No queries were rerun or credited with an
answer or speed change. The original refusals, slowdowns and limited
eligibility still apply.

## Reproduction

Run the unit tests with Rust 1.100.0. The maximum-size test prints
the ordinary `packed_fetch` lines for both policies and an additional
`fetch_frontier` line for each explicitly bounded case. In the engine,
`TL_PACKED_TRACE=1` enables those diagnostics.

```sh
cargo +1.100.0 test --locked -p triplelight-storage --lib \
  disk_index::reader::fetch::tests -- --test-threads=1 --nocapture
python3 - <<'PY'
import hashlib, json
from pathlib import Path
data = Path("bench/results/vldb-packed-controls/checked.json").read_bytes()
assert hashlib.sha256(data).hexdigest() == "8588eb67ae2978bda065936862992cb084545a588c5b063e9d603943ac8d278d"
arms = json.loads(data)["wdbench"]["fetch"]["arms"]
for arm in ("http.stream", "http.full", "ids.stream", "ids.full"):
    row = arms[arm]["totals"]
    print(arm, row["requested"], 2 * row["batches"])
PY
```
