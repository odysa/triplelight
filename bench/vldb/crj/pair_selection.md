# Streaming the prefix of a two-pattern path selection

## Motivation and attribution

The earlier [bound-key diagnostics](bound_selection.md) left
`paths/213` unchanged. A one-step producer was already testing its path
key during the second join. Its 507,985,944 B reservation peak exceeded
every other case in that panel. The case is now a training case for
this extension.

A separate threshold probe distinguishes the last allocation from the
dominant allocation. In the original worker at
`4a081bd35668413b4e3cfc71f0edabb310036b3d`, the first positive
reservation at `bgp/selection.rs:31` was 506,219,544 bytes. That is
exactly 21,092,481 × 3 × 8 bytes of live input IDs,
99.65% of the final peak. The last increment at `path/mod.rs:1208`
was 192 bytes. The peak, full memory ledger and bag agree with two
earlier runs using the same worker. The separate attribution report is
`bench/results/crj-posting-oracle/origins/paths-213-report.json` at
`924f427f806d0f35f62fcb03750863d1dcfb490d`.

```mermaid
flowchart LR
  subgraph Before
    A[Scan first predicate] --> V[Store all prefix rows]
    V --> H[Reserve live prefix IDs]
    H --> J[Probe second predicate per row]
    J --> M[Test and append survivors]
  end
  subgraph After
    S[Scan one returned batch] --> B[Charge batch and reuse one row]
    B --> P[Probe one complete adjacency]
    P --> T[Test and append survivors]
    T -->|Next prefix| B
    T -->|End of batch| S
  end
```

## Contract

The existing opt-in setting `TL_CRJ_SELECT=bound` enables the extension.
Consider exactly two binary triple patterns with fixed predicates.
They share one variable and introduce three distinct slots, including
hidden witnesses. The path key is the new endpoint of the second
pattern. Require one empty input mapping and no competing range,
filter, DISTINCT or sampled reordering. A supplied order is used
unchanged. A greedy order uses its original first pick with exact
cardinalities and stable ties. The sole remaining pattern is forced.
Other shapes continue through the prior operators.

For every first triple, the ordinary nested loop enumerates its
second-step matches before continuing to the next triple. The only
fixed first-step key is the predicate, so the first scan is in
predicate, subject, object order. A shared subject of the second
edge selects a PSO probe. A shared object selects a POS probe. The
probe emits the free IDs in ascending order. The fused path visits
exactly the same concatenation, replacing the first vector with one
reusable binding. The deterministic path test therefore sees the same
sequence, including repeated calls on equal IDs. Copying a successful
binding preserves every hidden witness, projected duplicate and slice.

For $N$ first-step matches and $W$ second-step matches the execution
issues $N$ second probes and $W$ predicate calls. Fusing the loops
eliminates retention of the $N$ full rows. It can interleave previously
separate scans and change locality. It gives no reduction in the
logical number of probes.

One shared writer holds the template and full growing output capacity
through the membership checks. The first charge includes template
slack. A refusal before the predicate is taken retains the prior route.
Storage creates a scan batch. Its three returned column capacities
are charged before the first nested probe and held until all probes
for that batch finish. Subsequent reservation failures, storage errors
or cancellation abort the whole query. Check cancellation before the
scan, at each batch, at least once per 64 prefix rows and candidate
matches, and at completion. The query charges here exclude storage's
internal cursor buffers, shared cache, allocator overhead and the
short interval while storage constructs the next batch.

An enabled plan with `path_selection=pair` records both original
pattern indices and a single joint step. `selection_prefixes` counts
first-step matches. `selection_tests` counts actual predicate inputs.
`selection_template_bytes` and `selection_batch_bytes` give the
template capacity and maximum returned batch capacity in bytes. The
fused output count excludes prefixes. Compare prefix counts separately
to avoid mistaking a change in trace granularity for less logical work.

## Differential checks

The synthetic oracle forms the ordered product of two two-by-two
relations and enforces equality on the middle ID. Exhaust 256 support
pairs, four orientation combinations, both supplied orders and four
accept masks. The greedy tests also permute the textual order for
every eligible first pick, including both directions of each tie.
That gives 8,192 fixed and 5,216 greedy evaluations per switch mode.
Run with the setting absent, unrecognized and enabled. Native SPARQL
tests use explicit and hidden intermediate variables, repeated projected
answers, sliced results, decoded terms and raw IDs. Resource tests
include an exact fit, a one-byte shortfall, five cancellation positions
and a storage error from either input after emitting a first witness.

## Diagnostic panel fixed before the first live fused run

Keep the [earlier worker protocol](bound_selection.md) and exact
query hashes. Use four fresh workers per cell in this order.

1. Unmodified baseline at `599025cb7bf2f44daa7a565228f719d166716606`.
2. Enabled preview at `e9b40e014037f33e36c71f8eff04278861b25b82`.
3. New candidate with the setting absent.
4. New candidate with `TL_CRJ_SELECT=bound`.

Mirror both arm order and query order. Use the default scheduler.
Run all seven previous cases at a 1,024 MiB query budget. Repeat the
four previous late-selection cases at 96 MiB as regression controls.
Run `paths/213` at 256, 8, 2 and 1 MiB. Keep all 120 attempts and
all failures. Check every completion against the independent bag,
the historical serialized reply and the original order. The fused
prefix count must equal the first step of the earlier plan. Other
cases must keep their earlier plan counters. Query budgets exclude
the separate 1,024 MiB cache. Runs are instrumented and untimed.

## A singleton regression

A graph with only `a p b` and `b q c` isolates the cost of keeping
one returned scan batch alive. Select the subject, join these two
predicates and end with `?k <urn:missing>* <urn:c>`. The absent step
makes the path test a simple equality check. No proof state is needed.

Using the six-index fixture with release libraries from
`53fe38ffc949f64822a998598e211419968b2357`, the original route
returns `a` at a 72 B query budget and fails at 71 B. Fusion fails
at 143 B and succeeds at 144 B. Its peak consists of one 24 B
template, 96 B of returned vector capacities and 24 B for the
accepted row. The earlier route peaks at 48 B of reservations and
also has a direct size check during row conversion. This adverse native example is
separate from WDBench. The `singleton_budget`
test reproduces both boundaries in fresh processes.
