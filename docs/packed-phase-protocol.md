# Native probe for phase-scoped acquisition

The [bank study](packed-bank-evaluation.md) established logical bounds
for an alternate source workspace. Test that alternative only in a
disposable worker. This is a structural and correctness experiment
on synthetic V5 data and a shared host, without timing comparisons.
Earlier data and the theoretical case counts are known.

Repeat the 48 opening geometries and five later phases in the
[earlier native acquisition](packed-acquire-evaluation.md). Add two
deliberate negative controls from the same fixture. Use half-open
frame ranges `1..26` and `1..39`, keeping `15..16`, at cap 8,383 B.
The first and last pure groups consume the whole cap. A mixed
middle group needs two temporary allocation phases including
the left group, or three with both neighbors. Preserve any increase
in requested allocation volume.

Compare four matched controls. Keep the previous copy and fixed
vector acquisitions unchanged. Add scoped temporary allocations
using original forward partitions and the descriptor-minimizing
partition at the same call count. Reuse the existing callback
verification and replay paths. The crossed matrix has 1,200 measured
phases. Reconstruct the fixture, group boundaries, legal phase
intervals, selected counters and all answer digests independently.
Include cancellable scans, every partial return on small layouts
and through a real multi-frame group, integrity failures, unsupported
vectors and proof that an infeasible plan cannot publish a lease.

For each phase retain source submissions and destination bytes,
buffer allocation count, total and peak capacity, live vector
table sizes, and process allocator requested bytes and live peaks.
Use the existing isolated allocation adapter. Distinguish actual
requested heap from the local charge and from RSS. Account for
any retained slot separately on replay. Preserve all unexpected
short returns, platform failures, and disagreements. No new unsafe
implementation, production edits, VM access or live dataset reads.

Pin the worker before registered execution. Use the existing single
low-priority target and one test thread. Cap collection at 180 s
and diagnostics at 8 MiB. Keep the input bank archive
`2ac77ba6f2323359746a5c9c19e72b6d10ad87dc4c30eef218c82e39f2ec6eff`
as a separate geometric reference.
