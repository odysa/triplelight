# Measuring vector fragmentation in the POS writer

## Question and development data

[Positional vectors](pos-vector-results.md) avoided page exchange
copies. On the six development inputs even the best measured variant
paid 215 extra submissions because a retiring payload or directory
could exceed 64 disjoint memory slices. Can a bounded online page
allocator recover these requests without moving the data?

All six inputs have already informed this proposal. An offline probe
over these exact page grants suggested inspecting aligned free runs.
A second probe found a synthetic counterexample when many short
prefixes enter before a long append. The controls below test physical
feasibility. They provide no independent test of generalization.

## Allocator

Always grant exactly one page from the original 496-page arena. Keep
the pending-prefix and pressure policy of [the page
pool](pos-pool-protocol.md). All new policies first append at the
next physical page in the same span when it is free. If this fails,

* `first` takes the first free page.
* `dyadic` chooses the lowest free aligned extent at the largest
  available width in 8, 4, 2, 1. Claim its first page. The choice
  8 follows from rounding 496 / 64 up.
* `deferred` uses the first free page on a span's first allocation.
  It then follows `dyadic`.

Unclaimed pages remain available to all streams. A grant may consume
the remainder of a previously chosen extent. Page numbering and
physical address coincide. Store occupancy and a summary of eligible
words per width in the idle histogram used by the scalar gather.
The current capacity, placement rule, file format and all existing
modes are unchanged.

For each accepted cell with J buffered and D direct runs, charge the
two ends of the file and both the body and directory. This fixes a
lower bound of `2 + 2 (J + D)` writer submissions on this schedule.
Any retiring span occupying up to 64 views reaches its individual
bound if the vector completes without retries. There is no guarantee
that this will hold for every span or input.

## Physical controls

Freeze the implementation before collecting physical data. Use a
single feature-enabled executable and the six preceding snapshots.
Run each configured pricing mode with all five older controls plus
`first`, `dyadic` and `deferred`. Retain all successes, policy vetoes
and failures. Require the same file lengths and digests, identical
pool grant and eviction counts, exact agreement with independent
per-page simulation, and no missing or duplicated requests.

For the candidate timing comparison, use all six permutations of
`preserve`, `dyadic` and `deferred` in repeated trials on the same
inputs. For each price and graph each mode occurs twice in each
position. Record cumulative time spent issuing positioned vector
requests, bytes written, actual request counts and worker wall time.
Include retries and scalar fallback issued for vector spans. Also
record time spent building and writing the views. This is a shared
Darwin host with no cache eviction or isolation. Preserve the
distribution and avoid speedup claims. Report control costs separately
from the repeated panel.

## Adversarial checks

Construct a long advancing chain and s two-frame chains. After the
first long frame, open every short chain, complete the long chain
and only then complete the short chains. Each frame has exactly one
512-byte body page and a 36-byte directory entry. Choose the largest
long chain fitting alongside the short prefixes, so no eviction can
explain a split. Sweep s from 0 to 95. Include a real writer test
where the long span exceeds 64 views. Verify the complete output,
including both byte streams. This construction tests the page writer
with synthetic frame lengths, independent of an RDF encoding.
