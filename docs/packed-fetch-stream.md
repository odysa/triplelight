# Streaming and compact storage for grouped reads

The earlier [price bound](packed-fetch-frontier.md) reduces how many
start records the grouped reader reserves. This study removes the
trace completely when grouping cannot pay for gaps, and reduces the
size of the remaining start records at positive prices. The bytes,
ordered read ranges, cap and validation contract stay fixed.

Both additions are opt-in. The existing `TL_PACKED_FETCH` selector
still determines whether grouping is active and sets the price.
Choose a value of `TL_PACKED_FETCH_FRONTIER` separately.

| Frontier setting | Price zero | Positive price |
|---|---|---|
| Absent | Original vector and queue | Original vector and queue |
| `bounded` | Two queue slots at most | At most $c+2$ full slots |
| `stream` | No planning vector or queue | Deferred vector and at most $c+2$ full slots |
| `compact` | Same streaming path | Deferred vector and at most $c+2$ eight-byte slots |

Here $c$ is the actual integer price computed per batch. The slot
count never exceeds the number of requests. A zero price always
occurs with `exact`. Even with larger byte allowances it can occur
when all frames fit in one contiguous read. Grouping remains disabled
unless `TL_PACKED_FETCH` is set explicitly. A bad selector, invalid
range, failed compact conversion or refused reservation can decline
before the first load or visitor. Once execution starts, errors are
propagated without switching to another plan.

```mermaid
flowchart LR
  subgraph Before
    A[Validate and retain requested ranks] --> B[Price the batch]
    B --> C[Full-width live starts]
    C --> D[Trace back cut positions]
    D --> E[Read and visit]
  end
  subgraph After
    V[Validate and count without retaining ranks] --> P[Price the batch]
    P -->|Zero| G[Stream longest contiguous groups]
    P -->|Positive| T[Retain ranks and use compact starts]
    T --> H[Trace back identical cuts]
    G --> R[Common load and visit logic]
    H --> R
  end
```

## Why the streaming cuts are identical

Assume requested positive-width intervals $[s_i,e_i)$ in ascending,
nonoverlapping order. Each whole interval fits the cap. At zero
price, reading any positive gap strictly increases bytes over reading
each interval independently. No optimum buys a gap. Split at every
gap, leaving independent contiguous runs. Within a run all partitions
use the same bytes, and the secondary objective minimizes calls.

In a contiguous run the greedy rule always takes the longest feasible
prefix. After $k$ calls it reaches at least as far as any other
$k$-call partition. Inductively, a later starting point for the next
group cannot reduce the farthest reachable end. Now consider a prefix
ending in the $k$th greedy group. Its final group can start immediately
after the greedy reach with $k-1$ calls, and no later. Starting later
would require the other $k-1$ calls to reach farther than greedy.

The ordinary optimizer discards the older start when scores and
prior call counts tie, so it chooses this **latest feasible final
start**. Recursing on the preceding prefix produces every earlier
greedy cut as well. The argument includes equality at the byte cap.
It relies on the reader's tie rule and excludes per-request size
classes, alignment restrictions and position-dependent charges.

The implementation validates the entire batch before issuing any
call. On a zero-price batch, one forward cursor then finds the next
group and another supplies the requested ranks for the callback.
Both consume the caller's immutable windows. This uses constant
additional planning space and linear work. It needs the replayable
request list and block metadata, with no rereading of payloads.
It does not solve a one-pass score-only problem over unknown future
requests.

## Positive-price representation

A normal live start stores the pair $(D_{i-1}-s_i,N_{i-1})$ and
request ordinal $i$. Here $D$ is cumulative price and $N$ is the
number of calls. With at most 2,048 requests, each feasible as its
own 262,144-byte or smaller call, and call price at most 4,096,
singleton service gives the uniform bound

$$
0 \le D_t \le 2048(262144+4096) = 545259520 < 2^{30}.
$$

The compact record stores $D_{i-1}$ in 32 bits and $N_{i-1}$ and the
local request ordinal in 16 bits each. To compare records, the reader
recovers $s_i$ from the immutable request and subtracts after widening
both operands to signed 128 bits. Neither the global block rank nor
the file offset is narrowed. The reconstructed key and expiry boundary
equal the ordinary ones, including offsets close to $2^{64}-1$.
Every conversion into a compact slot is checked. Compile-time bounds
cover the largest admitted batch, payload cap and price.

Deferring frame allocation at positive prices requires another pass
through the requested ranks. Reconstructing keys also needs metadata
lookups during queue operations. These costs can offset the smaller
allocation. The ordinary and `bounded` modes retain full-width keys.

## Independent execution check

[Receipt](../bench/results/vldb-fetch-frontier/checked.json)
· [Python oracle](../bench/vldb/packed_fetch_probe.py)
· [Rust driver](../bench/vldb/packed_fetch_probe.rs)

The probe compiles two standalone programs with Rust 1.100.0. One
takes the original grouped reader from
`ed33705aefcbf06dd5332fd5cf146186be2130e9` and the other takes the
updated source verbatim. The harness supplies block metadata, the
256 KiB cap and load and visit callbacks. Every callback checks both
the rank and all delivered bytes against its absolute position. The
source is simulated, with one requested frame per window. No graph,
network service, worker or disk page cache is involved.

The 261 inputs include 125 short gap products, six cases just below,
at and just above the cap at two offset origins, 128 seeded mixed
requests, and two 2,048-frame batches. Some widths and offset jumps
are deliberately outside the compressed graph format. The two
binaries run in fresh processes for each setting. Python enumerates
each feasible final call at every prefix and chooses the least
weighted cost, then fewest calls, then latest start. It recovers the
entire ordered sequence and requires exact agreement with the Rust
log, including every requested offset and length.

All 3,915 combinations agreed, from 261 inputs, three price policies and
five executions per policy. The five are the pinned original, updated
source with storage selector absent, `bounded`, `stream` and `compact`.
The probe also checked 783 declines with missing or unknown policy
settings, and 20 declines covering single-window, overlap, overflow,
oversize-frame and oversize-batch inputs. All occurred before
callbacks. The Rust unit suite separately compares the exact cuts on
24,552 small plans. It exercises ranks above 65,535, endpoints near
the 64-bit maximum, narrow conversion failures, ties, requested and
skipped corrupt frames, early interruptions and short reads.

### Cumulative candidate reservations

These figures add **requested queue bytes** across batches for each
setting. The original and the updated source without a frontier
selector agree on all measurements in this table.

| Price policy | Zero-price batches | Original | Bounded | Stream | Compact | Calls in each arm | Fetched in each arm |
|---|---:|---:|---:|---:|---:|---:|---:|
| Exact | 261 | 371,856 | 25,056 | 0 | 0 | 3,740 | 7,035,217 |
| Twice | 1 | 371,856 | 300,720 | 300,624 | 50,104 | 1,468 | 7,531,445 |
| Quad | 1 | 371,856 | 355,104 | 355,008 | 59,168 | 1,204 | 8,501,751 |

A wide slot occupies 48 bytes on the tested 64-bit ABI. The original
slot counts are projected directly from requested frames. The new
reservation diagnostics are checked against the input counts, price
bound and record widths. The separate frame vector has 7,747
cumulative entries originally. Both deferred policies remove every
entry for exact and retain 7,743 for twice and quad. Only the
zero-price cases avoid this vector. A full batch of 2,048 such
requests avoids 49,152 bytes of frame records at 24 bytes each,
even during the later payload read. Every arm still uses its
ordinary payload buffer and the caller's request windows. The
queue itself is released before payload processing.

These counts do not measure RSS, allocation overhead or elapsed
query time. The stronger allowance can increase actual bytes read
substantially. None of these memory changes promise a latency gain
or justify enabling grouped reads by default.

### Reproduce

Run in this revision from the repository root with Python 3.14 and
Rust 1.100.0. The Python program gets the original fetch module
through `git show`. For a shallow checkout use `--original FILE`
with the pinned source. The original SHA-256 is enforced in both
cases. The reservation counters in the reference receipt assume
48-byte wide candidates.

```sh
e=bench/results/vldb-fetch-frontier
shasum -a 256 -c "$e/SHA256SUMS"
python3 -B bench/vldb/packed_fetch_probe.py | cmp - "$e/checked.json"
cargo +1.100.0 test --locked -p triplelight-storage --lib \
  disk_index::reader::fetch::tests -- --test-threads=1 --nocapture
```
