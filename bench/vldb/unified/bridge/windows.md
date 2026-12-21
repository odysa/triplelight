# Budgeted successor intervals for suspended paths

This opt-in adapter tests whether the ordered relation boundary suffices
for short, reusable path probes without assuming any particular codec.
The engine and its persistent store are unchanged. Doubling is a standard
online batching technique. We establish a narrow accounting guarantee and
a matching single-list limit here to define the control.

```mermaid
flowchart LR
    subgraph Before
        P[Resume path] --> S[Independent seek] --> I[Ordered index]
    end
    subgraph After
        R[Resume path] --> H{Admitted probe}
        H -->|no| V[Independent seek]
        H -->|yes| T{Interval covers key}
        T -->|yes| B[Local answer]
        T -->|no| L[Bounded ordered visit]
        L --> D[Verify prefix and strict order]
        D --> B
    end
```

## Contract

A probe represents one permutation in one immutable snapshot. Reserve its
complete inline size before construction. Refusal keeps the ordinary probe.
Eight direct-mapped slots each hold a full two-ID key, lower bound, ordered
suffix and end flag. Different prefixes that hash alike replace one another.
A slot cannot serve another order, probe, key, snapshot or query. The
caller must request a frame probe. Ordinary count and scan paths bypass it.

A successful refill starting at `lo` collects up to `w` successive keys
from the exact range, validating each one. The slot is invalid during a
refill. Unless the source exhausts or the last key is the maximum ID, the
certificate covers only the closed interval from `lo` to that key.
Exhaustion certifies the entire remaining suffix, even if empty. A key
above the last buffered value at a full, nonterminal page requires another
probe. Membership in a gap inside a certified interval is exactly false.
A successor hint also checks that the previous key itself is present.
All claims assume the relation implements the ordered contract, including
complete enumeration. No finite order check can detect every omission.

`Windows::Tiny` and `Windows::Wide` read up to 8 and 128 IDs respectively.
`Windows::Adaptive` starts at one and doubles to a cap of 128 only when

* the key is unchanged and the previous buffer was nonterminal,
* every slot in that buffer has been delivered in order at least once, and
* the requested lower bound is exactly the previous last ID plus one.

A counter advances only at the first still-unconsumed position. Random
seeks, repeated hits or membership checks cannot fabricate a complete
pass. A revisit that later delivers missing positions in order is valid.
All arithmetic on the last ID checks for overflow.

## Stopping guarantee

Let $H$ count successful ID returns by two-key `seek` and `next_in_frame`
through this probe. Let $L$ count suffix IDs passed into its windows by
the relation. For every prefix of **completed** calls on a valid relation,
including a prefix ending in exhaustion or cancellation between calls,
the adaptive policy satisfies

$$H=0 \implies L=0, \qquad H>0 \implies L \le 2H-1.$$

Partition refills by slot and then into maximal runs starting at width one.
Within a run let $s$ be the number of IDs in earlier full windows. Growth
requires at least $s$ distinct returns of positions in those windows.
The next width is at most $s+1$ since the widths are $1,2,4,\ldots$
until the cap and constant thereafter. A nonempty refill returns at least
one new ID, so at that boundary $L_{\rm run}\le 2s+1$ and
$H_{\rm run}\ge s+1$. An empty refill adds nothing. Hits do not increase
$L$. A reset or eviction abandons the old run without spending its credit
again. Summing over nonempty runs proves the bound even for interleaved
requests. There is no such bound for the eager controls. A single request
can pay for 128 keys.

For one uninterrupted, unbounded list with no retained state initially,
assume a policy obtains IDs only by ordered visits of at most $M$ IDs and
commits a whole batch before returning its first key. Assume any consumer
may stop immediately after any answer, and require the same bound. After
$k$ batches at most $s_k$ useful distinct list positions have been obtained,
with $s_0=0$ and

$$s_{k+1} \le s_k+\min(M,s_k+1).$$

Indeed at most $s_k+1$ distinct forward steps have been requested when
the next batch must supply its first new answer. Total issuance there
cannot exceed $2s_k+1$. Earlier prefetching and repeated positions can
only tighten that limit. With $M=128$, the adaptive rule attains the
recurrence at each refill for a sequential consumer requesting the
successor of the previous key. It therefore minimizes the number of
nonempty visits for each such prefix in this model. This statement excludes
the possible final visit to prove exhaustion. It gives no optimality for
multiple lists sharing slack, arbitrary jumps or online algorithms that
can suspend a physical decoder inside one visit.

## Accounting boundaries

The bound counts emitted keys of the windowed access only. It does not
bound bytes, internal rank operations, hidden decoder work, time or the
work of a rejected malformed batch. A layout synthesizing an order may
decode a whole region to return one key. Startup verification, full tail
scans and plain seeks carry their own counters. The bridge's `streamed`
counter also includes other visits. Only isolated windows can use that
counter as $L$ directly. `frame_work` records issued requests, physical
reads and local advances independently of the relation's traffic ledger.
The memory meter reserves the window object including the fixed arrays.
It excludes allocator overhead and does not limit the index's own memory.

Run `cargo test --locked --lib ordered::window` in this directory. The
suite checks every stopping point through the cap, recurrence equality,
collisions, interleaved suspensions, holes, maximum IDs, exhaustion,
refusal, invalid order and incomplete progress.
