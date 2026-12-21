# Driving OPTIONAL multiplicities from ordered unary posting intersections

The [ordered](factor_joined.md) and [point-read](factor_follow.md)
schedules differ in how they fetch OPTIONAL degrees. Both need
the sorted mandatory keys and their weights. A set intersection
can supply these directly when each mandatory constraint fixes
the predicate and the opposite endpoint. This makes the storage
decision independent of the OPTIONAL decision.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Prefix totals] --> B[Scan smallest prefix]
        B --> C[Count remaining constraints per key]
        C --> D[Consume weighted live roots]
    end
    subgraph After
        E[Same totals] --> F{All unary and eligible?}
        F -->|no| G[Original scan]
        F -->|yes| H{Posting intersection}
        H -->|refused before output| G
        H -->|ordered distinct keys| I[Consume each at weight one]
        H -->|failure| J[Abort and discard]
        I --> K[Same OPTIONAL consumer]
        G --> K
    end
```

Enable `TL_OPTIONAL_ROOTS=packed` together with
`TL_OPTIONAL_MASS=joined` or `follow`. Without these options the
mandatory source stays unchanged. The common ordered reader also
supplies the existing weighted endpoint builder. It accepts up to
eight resolved prefix pairs in fixed stack space. The OPTIONAL
route needs two to eight positive mandatory lists and at least
one resolved repeatable OPTIONAL spoke. Prefix totals come from
the original scan selection. A zero mandatory total still ends
the component early.

For each subject variable use POS with fixed predicate and object.
For each object variable use SPO with fixed subject and predicate.
RDF graph triples form a set, so a fixed pair gives either zero
or one match at a root. Consequently the mandatory product equals
one exactly on the intersection. Repeating a restriction leaves
that product unchanged. These are RDF term identities, including
distinct lexical forms for numerically equal literals.

The [original recognizer](optional_mass.md) requires independent
leaf variables. Under the SPARQL
[LeftJoin definition](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin),
an OPTIONAL group contributes the product of its spoke degrees
if every spoke is present, and one otherwise. Separate groups
multiply, including independent uses of the same posting.
For each emitted mandatory root the consumer adds its base copy
and the same checked excess as before. Strict order and exact
intersection membership give the same sequence of corrections
and intermediate overflow behavior. Correlated leaves, an
unbound root, filters and expression errors retain ordinary
evaluation under the existing eligibility rules.

An empty accepted intersection emits no key and returns zero.
A pre-output refusal keeps all work already done and runs the
ordinary scan. A refusal after emission, a nonpositive or
nonincreasing key, or a disagreement between reported and
delivered length is a storage failure. A reader or nested
degree error and cancellation discard the partial result.
The current disk reader releases its pool mutex before invoking
the consumer. Resident postings can remain pinned across nested
reads. This requires a snapshot that supports such reads.
Installed disk and overlay behavior do not establish this
property for an arbitrary backend.

The fixed prefix array and bounded totals array add stack space.
Descriptors and OPTIONAL heads keep their original query
reservations. Posting workspace and retained postings use the
reader pool. Probe totals alone omit this pool and its work.

## Separating scalar probes from projection

Let B be the original mandatory scalar probes, including n
prefix totals, dead keys and terminal seeks. Let W and A
be the complete scalar probes of the ordered and point-read
schedules. For an accepted mandatory source write W' and A'
for their scalar probes. Internals of the posting intersection
are accounted separately. The same ascending sequence of roots
implies, for one successful eligible component,

```text
W' − n = W − B = S
A' − n = A − B = S + F − H
```

Here F and H are failed and successful point reads. Each attempt
is sponsored by a distinct prior overlap, so F + H ≤ X, where
X counts live overlaps across directed OPTIONAL postings.
The ordered consumer seeks and counts each such overlap, hence
S ≥ 2X. This gives 2(A' − n) ≤ 3(W' − n), including S = 0.
It also gives a 3/2 comparison if the same nonnegative cost is
added to each suffix. The stronger [earlier ratio](factor_follow.md)
uses B ≥ nd for d live roots. Replacing B with n removes that
premise. Neither a shared internal cost nor a bound on bytes or
CPU follows from this coupling.

The plan records requests, lists, pre-output declines and
delivered keys. Validate each planner decision, OPTIONAL suffix
and typed scalar independently. A posting build accounts payload
frames, direct bit masks, packed lanes, decoded rows, donor work
and workspace. Count hits separately. Frame row partitions cover
only the reported projection work. Index counters cover the
whole request. Adding projected payload bytes to index reads
could count the same work twice. Leave phase timers disabled
because the projection callback includes nested consumer work.

## Frozen scope and synthetic design

The [static census](../../results/optional-compressed/scope.json)
uses all eligible stars from the [pinned sources](factor_scope.py).
It finds 47 derived COUNT requests and 47 syntax-level components,
all POS. Forty-five have two mandatory constraints and two have
three. One contains a grouped OPTIONAL and none reuse an OPTIONAL
posting. Twenty-six have earlier matched typed SELECT bags
covering 49,330 rows. Three have only independently supported
lengths for 72,963 rows with blank nodes. Eleven have lengths
only from the same engine and seven lack a completed reference.
These groups remain separate. A derived count supplies no new
typed SELECT bag.

Use [14 cases](factor_compressed_cases.py) on the same graph per
scale. Twelve have eligible sources, nine POS, two mixed and one
SPO. Two controls retain their original mandatory scan. Include
duplicate constraints and groups, zero overlap, a guard eliminating
repetitions, skew, alternating keys and inverse directions.
Check small inputs by explicit mapping enumeration and both
sizes by complete generated degree maps. The graph sizes are
15,488 and 246,368 triples.

Cross both schedules with four source controls. Scalar disables
the new path. Cursor enables it with a forced planner refusal.
Packed requests the posting path and auto uses the existing
intersection scores. Keep `TL_PACKED_TAIL=full`,
`TL_PACKED_SOURCE=all` and `TL_PACKED_LAYOUT=adaptive` fixed.
Clear inherited experimental settings in every process.
Use eight cyclic start positions, alternating which of plain and
traced runs first. Collect initial and repeated requests in each
fresh worker. Preserve all 3,584 starts and 7,168 attempts with
the [original shared-host limits](factor_race.md).
Report lower medians over eight observations. Compare each
policy with the scalar source and the cheaper forced source per
metric, keeping losses, ties and zero denominators. Timings
describe this diagnostic host only.

Recreate the syntax census using a private pinned checkout and
the public reference receipts.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-compressed
python3 -B "$B/factor_compressed_scope.py" "$CHECKOUT" bench/results/vldb-wave75 > "$OUT/scope.json"
cmp "$P/scope.json" "$OUT/scope.json"
```
