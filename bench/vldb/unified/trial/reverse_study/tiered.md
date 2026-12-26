# Reverse-list admission and intersections

This is an isolated relation reader over opaque RDF IDs. It leaves snapshot
and WAL readers unchanged. All list variants share one compressed subject
sequence for both POS and OPS. The index denominator excludes the term
dictionary, statistics and the benchmark input.

## Reproduce

Run in this directory with the [registered 100M projection](../scale.md).
Use a clean environment. Do not run other queries, imports or builds on the
measurement host. Record the machine, boot, source revision and checksums.

```sh
cargo +1.100.0 test --locked --manifest-path ../Cargo.toml --bin relation-trial reverse_lists
cargo +1.100.0 build --release --locked --manifest-path ../Cargo.toml --bin relation-trial
python3 -B -m unittest discover
python3 -B full_packet.py run FIRST --binary "$TRIAL" --spo "$SPO" --starts 2 --scans
python3 -B full_packet.py run SECOND --binary "$TRIAL" --spo "$SPO" --starts 2 --tiered
python3 -B full_packet.py pack FIRST FIRST.json.gz
python3 -B full_packet.py pack SECOND SECOND.json.gz
python3 -B full_packet.py audit FIRST.json.gz --sha256 "$FIRST_PAYLOAD" --tables FIRST-tables
python3 -B full_packet.py audit SECOND.json.gz --sha256 "$SECOND_PAYLOAD" --tables SECOND-tables
```

Add `--keep-images` to retain successful builds for later read-only
ablations. Pack verifies retained image digests. Failed runs retain their
images regardless of this flag. Images are private and are never packed.

Each pack prints the uncompressed payload SHA-256. Keep each pin independently.
The first experiment includes separate 180 s broad-scan processes. The second
isolates the new candidate and meet choices on the 697 targeted requests.
Add `--scans` to the second registration to include both packets. Do not pool
results across registrations or assign a latency to an unrun operation.
Answer proofs check ordered SHA-256, fold, row count and scalar. A failed
proof blocks timing of that packet. First and repeated timings share a
process and check fold, row count and scalar. File residency is unknown.

| Control | Change within a registration |
| --- | --- |
| A | Production relation adapter |
| D-fixed | Succinct layout with the registered fixed recipe |
| D-lists | Coarse admission and packed gaps |
| D-lists-stride | Coarse admission and affine low-bit normalization |
| D-tier | Coarse admission followed by a second tier in unused space |
| D-tier-meet | Same image as D-tier with direct intersections on two hits |

The two new controls are post hoc. The first experiment exposed expensive
medium-degree reverse runs. The admission rule reads no benchmark requests.
A separate workload is needed to check generalization.

## Admission invariant

A stable terminal permutation puts all subjects of one predicate-object pair
in a contiguous run. For N distinct rows take every S-th position starting
at S−1. Every run of length at least S contains one such position. Exact
degrees discard shorter runs, including those hit by chance. The normal
stride is max(256, ceil(N/128)). The fine stride uses 65,536 instead of 128.
Both tiers require a 64-hit sample of at least 8,192 logical bytes. The
forecast is the sample bytes times the run length divided by 64, with
saturating multiplication and downward rounding. It is a cost proxy.

The writer makes two streaming passes over sorted SPO rows. The first
computes exact wire prices with the same block model as the encoder. The
second emits selected postings in subject order. Both skip adjacent
duplicates, verify full keys after hash filtering, and resolve collisions
by sorted search. Every nonempty directory pays 48 framing bytes plus 40
bytes per entry, 24 bytes per block and all residual and tag bytes. These
charges fit in floor(base bytes / 25). An empty directory emits the base
image unchanged. The persistent cap does not cover construction scratch.
The pending-block buffers alone use up to 65,536 × 256 × 8 bytes.

Replay checks the degree threshold, sample size and cost, aggregate degree,
wire bounds and forecast inequality for each reported directory. The pinned
100M projection has distinct rows. For other inputs with possible duplicates,
the sum of admitted degrees gives a conservative lower bound on distinct
rows. These checks cannot reconstruct omitted candidates or verify individual
residual widths from a receipt. If every D-fixed build fails, the auxiliary
bytes and budget stay unknown. Other arms retain their results without
certifying the 4% cap. A wrong scan length remains a failed proof and
blocks its timing packet.

1. Finer sampling includes every eligible coarse run. Reapply the coarse
   density ordering, exact byte charges and key tie breaks first. By
   induction each decision has the same inputs and remaining capacity as
   in D-lists. A replay rejects a missing or modified coarse admission.
2. Among remaining fine runs with forecast greater than wire price, scan
   descending forecasts and buy every affordable run. At equal forecast
   prefer lower price and then key order. With coarse choices fixed this
   minimizes the maximum forecast of any omitted eligible fine run. If the
   largest omitted forecast is F, all earlier purchases and this run
   together exceed the remaining budget. All have forecast at least F.
   Any solution with maximum omission below F would need them all. If
   every run fits there is no omission.

This second guarantee applies only to forecast values for the admitted
candidate family. Rare requests, an atypical first 64 rows, high cumulative
demand on a small run or directory comparisons can defeat it as a latency
policy. Run `python3 -B pressure.py` for synthetic pressure cases on the
coarse policy. Never use their nominal costs as measurements.

## Direct intersections

```mermaid
flowchart TD
    A[Two ordered prefixes] --> B{Both project subjects?}
    B -->|No| Z[Base intersection]
    B -->|Yes| C{Two paid directory hits?}
    C -->|No| Z
    C -->|Yes| D[Compare block fences]
    D -->|Disjoint| E[Skip by last ID]
    D -->|Dense overlap| F[Two ranks on the other block]
    D -->|Sparse overlap| G[Compare residual IDs directly]
    E --> H[Retire the earlier ending interval]
    F --> H
    G --> H
    H -->|Both remain| D
```

The two controls must have the same serialized image length and digest.
A failed second lookup still pays both probes. The reader caches the
current fences. A skipped block needs no residual read. At overlap, all
possible matches lie in the closed interval from the greater first ID to
the smaller last ID. Dense intervals contain every ID in that range. A
count needs only the two ranks on the opposite operand. A self-count uses
the stored degree. Sparse enumeration restores individual IDs as needed.
The read lower bound includes eight bytes for a self-count and sixteen
for other two-hit intersections. A failed second lookup reads neither
degree. A direct posting lookup reads eight degree bytes on a hit unless
the range bounds already imply an empty interval.
No result vector, decoded triple buffer, or successor of the maximum ID
is needed. Both cursors advance on a tied upper fence. Otherwise the
earlier ending block retires, so the next overlap is disjoint and larger.
A callback cancellation stops enumeration immediately.

In proof traces, `block_headers` counts full headers read and
`fence_probes` counts additional 8-byte comparisons. `opened_blocks`
counts blocks examined for matching or enumeration, including dense
blocks. `residual_probes` counts nonzero-width residual accesses, including
rereads, and is omitted for zero. `read_bytes` is logical traffic.
`decoded` counts reconstructed triples, not single subject IDs. The first
proof record carries the static tiered directory. Each later record only
carries operation counters. Timing omits trace serialization.

The primary 1.5× per-operation check uses integer nanoseconds and counts
every strict exceedance. It stays blank when a scheduled comparison has
no usable pair or either clock is unresolved. A second descriptive column
counts exceedances costing more than 100 microseconds. This column cannot
waive the primary gate. The original slots include repeated query shapes,
so consult both the full and first-occurrence groups.
