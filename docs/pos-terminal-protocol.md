# Terminal views with a fixed request budget

The [periodic capacity study](pos-page-prices.md) allows direct views
of the last encoded body and directory entry. Can direct views reduce
staging on irregular arrivals without increasing write requests?
This is a standalone forecast. Preserve the current pooled writer.

## Frozen comparison

Use the same 496 pages, 512-byte page size, 96 active slots, dyadic
allocation and 64 views per positional submission as
[the size-first baseline](pos-admission-results.md). Schedule one
body span and one directory span per output pair. Count the two
file-end writes. A view of a noncontiguous terminal counts separately
even if its bytes would have fit in an earlier page.

| Label | Schedule and terminal rule |
|---|---|
| baseline | Original grants, original release, copy complete runs |
| natural | Preserve every grant, guard only ends visible from the next rank |
| unguarded | Mark all ends, preserve grants, submit a final view without checking splits |
| guarded | Mark all ends, preserve grants, guard the two spans independently |
| early | Use the marked partition, retire immediately, stage nonsingletons |
| early-direct | Use the marked partition, retire immediately, pass the final views directly |
| natural-direct | Bypass appends at natural ends before checking capacity, allow the partition to change |

The primary comparison is `guarded` against `baseline`. This is a
pointwise claim on modeled requests and staging bytes. Also record any
increase in views and every forced copy. Preserve the order-only
`early` ablation to isolate the role of occupying already released pages.

Mark one bit per logical rank through an additional planning pass
over the current order and widths, with no payload access. Retain
the baseline grants and their lifetimes even when the terminal writes
at its own arrival. Ignore the later release for output, while freeing
the pages according to the original schedule. Given v views for the
already retained prefix and w after staging, submit a final view only
if `ceil((v+1)/64) ≤ ceil(w/64)`. Otherwise use the staged span. Count
the logical bitmap cost in marked variants. Its lifetime and access
pattern may increase CPU cost even when a spare bit exists in a slot.

## Cases

Use the earlier 21 physical placements, twelve additional placements,
nine vetoes and four previous synthetic transfers as development data.
Compute all schedules and retain all losses on each. Check the four
[seeded families](../bench/vldb/packed_study/terminal_inputs.py)
only after freezing the policies and generator.

| Family | Independent waves | Active chains at wave start | Length range | Seed |
|---|---:|---:|---:|---:|
| Small chains | 41 | 40 | 2–7 | 4001 |
| Slot waves | 13 | 142 | 2–8 | 4021 |
| Long mixed | 2 | 5 | 480–800 | 4051 |
| Rare large | 7 | 39 | 12–48 | 4091 |

Chains can merge across a wave boundary whenever adjacent ranks
arrive in increasing order. Preserve those continuations. Add a
separate adversary where a last view crosses the submission limit.
Validate run intervals, staging and total emitted bytes independently.
This study assumes full positional submissions and synchronous source
lifetimes. Preserve short writes and retry handling as production
requirements for any future implementation. No throughput, latency,
peak RSS, storage reduction or cache performance claim follows.
