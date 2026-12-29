# Construction, grading and observed differences

## One default graph

[The generator](suite.py) emits fixed-width local names under
`http://example.org/lane/` in a deterministic N-Triples stream. The graph
has 9,602,776 bytes and SHA-256
`28ab027cc5b5dfebaca90ce6aaa4c716fff8838782b8be23a03469c28e7cd035`.
The SHA-256 of its fixture checksum list is
`ea186ff020fc2d22ebf8abf3ec9fd49aede50e4e0ce3e36d821cd800ed21da75`.

| Predicate | Triples | Construction |
|---|---:|---|
| `small` | 160 | Twenty A–E edges, including A, B and C for q000. R takes the selection one past the 20-row seed limit. Other edges include a self-loop, a literal spelling an IRI, integer, Boolean and language-tagged terms. |
| `kind` | 65,545 | Every subject s00000 through s65543 has a tag. s16382 has both C and R. A and D interleave. The one-eighth floor is 8,193. |
| `P` | 33,299 | Subjects s00000 through s16384 have one edge each except seven holes and five runs. Every object is unique. |

The 22 short queries exercise widths 1, 8 and 9, repeated list entries,
absent and known-empty lanes, projection duplicates, subject and predicate
variables, mixed terms, NOT IN, conjunction, slices, VALUES, OPTIONAL, a
computed IRI, GRAPH isolation and SUM. Fallback cases test answer semantics.
An inner relation may qualify even if an enclosing form cannot.

The 15 payload queries project the driver in a subquery before
`?s x:P ?v`. A constant tag gives a no-IN control. For the remaining
queries let `m(s)` count matching `kind` edges of subject `s` and let
`d(s)` be its payload degree. A repeated IN constant contributes once.
Two matching tag edges still contribute twice after projection to `?s`.

| Tag | Subject numbers | Driver rows | Payload matches |
|---|---|---:|---:|
| A | 0, 4, …, 16376 | 4,095 | 4,605 |
| D | 2, 6, …, 16378 | 4,095 | 4,092 |
| B | 16380 | 1 | 0 |
| C and R, each | 16382 | 1 | 4,097 |
| E | 16384 | 1 | 4,103 |
| Z | 65543 | 1 | 0 |
| noise | Remaining subjects | 57,350 | 16,402 |

The total join cardinality is `sum_s m(s) d(s)`. Distinct object count is
`sum_{s with m(s)>0} d(s)` because each object belongs to one edge.
Distinct subject count includes exactly the subjects with positive
multiplicity and degree. For A–E this gives 16,897 matches, 16,897 objects
and 8,187 subjects. Replacing E by R puts a duplicated key on opposite
sides of the 8,192-row split in logical subject order. Both copies have
4,097 matches. Replacing E by Z gives an absent final key.

Holes occur at 254, 255, 500, 8190, 8192, 8194 and 16380. Run lengths
are 513 at 256, 8 at 257, 8,205 at 4095, 4,097 at 16382 and 4,103 at
16384. The unrequested odd run exceeds 8,192 edges. Probe IRIs encode
exact object ranks, including neighbors that must be absent. The
`merge_slice` offset crosses the join from subject 16382 to 16384.

For the A driver, the suffix after subject 252 starts 253, 256, 256,
256, … . Guessing offset 3 for 256 skips the true first match at 1.
After subject 256 the remaining keys begin with eight 257s followed by
258, 259, 260. The guessed offset for 260 is 3 and the true offset is
10. These finite examples require both sides of a lower-bound check.
They concern logical numeric order. Stored ID distances and scan batch
boundaries can change with construction.

The payload plan changed from a cursor under postings to a merge under
ordered seeding for `merge_8192`, `merge_8193`, `merge_duplicate`,
`merge_edges`, `merge_edges_dup`, `merge_group`, `merge_group_dup` and
`merge_missing_tail`. In both modes `merge_4095` took a cursor.
All six remaining payload joins took a merge in both modes.

## Two ways to check the answers

The generator derives counts, offsets and selected pairs from strided
populations and exceptional degrees. [The independent scan](tests.py)
parses the actual N-Triples and enumerates matching pairs and group
members. It checks all 37 case templates, including the full ordered
bindings of the sampled-edge queries. This finite reference does not
implement general SPARQL. Count queries alone cannot detect all possible
object substitutions.

The JSON profile requires `head.vars` and `results.bindings`. Header
variable order and object key order are immaterial. Binding sequence,
multiplicities, variable presence, RDF kinds, lexical forms, datatype and
language tags must match. An unbound variable is omitted. Every multirow
query sorts the projected bindings, with ties yielding identical values.
The 37 answers contain 238 bindings in total. Missing files, duplicate JSON
keys, nulls, extra fields, invalid UTF-8 and files over 1 MiB fail.
An early test draft underestimated the largest pretty-printed oracle.
Two 8 KiB assertions failed at 8,762 and 8,540 bytes. The tests use 9 KiB.
The original generator comment understates this size. The fixture and
1 MiB grader limit stayed unchanged.

## ARQ 5.4.0 observations

Each invocation requested strict mode, parsed the same graph with zero
warnings and returned 37 SELECT results. The initial invocation had eight
differences. Five separate diagnostic invocations then gave the following
results. The treatment names identify calls made after `ARQ.setStrictMode()`.

| Treatment | Additional API calls on ARQ | Exact | Mismatches |
|---|---|---:|---|
| `strict` | None | 29/37 | All eight below |
| `none` | `enableOptimizer(false)` | 29/37 | All eight |
| `noexpand` | `setFalse(optFilterExpandOneOf)` | 36/37 | Only `in_bound_values` |
| `noplace` | `setFalse(optFilterPlacement)` | 30/37 | Seven repeated-list cases |
| `both` | Both `setFalse` calls above | 37/37 | None |

The outputs determine these comparisons. No specific internal ARQ plan
or behavior of other versions is inferred. In particular the label
`none` records an invocation without claiming that all rewrites stopped.

| Case | Expected | Observed where different |
|---|---:|---:|
| `in_eight` | 20 rows | 24 |
| `in_nine` | 20 rows | 29 |
| `in_project_bag` | 14 rows | 18 |
| `merge_8193` | 16,897 matches | 21,502 |
| `merge_nine` | 16,897 matches | 25,599 |
| `merge_edges` | 39 rows | 54 |
| `merge_slice` | 5 rows starting at s16382 | 5 different rows starting at s15700 |
| `in_bound_values` | A once and B three times | Only B twice |

In the first seven queries, equality to an IRI in the list tests a
Boolean condition. Matching the same IRI twice cannot add a solution.
The seven discrepant outputs can all be reconstructed by multiplying
each matched edge by the number of occurrences of its tag. Repeating A
adds 4,605 matches. Repeating C as well adds another 4,097. Both DISTINCT
counts stay unchanged.

In the last query the row `(q000 UNDEF)` joins to A, B and C. The filter
keeps A and B. Two additional `(q000 B)` rows each join once. Omitting
the initially unbound row reproduces the two B bindings observed in
the discrepant result. [The checker](observations.py) verifies both
finite explanations against every differing typed row. Both checks were
developed after the initial discrepancies. The answer key stayed fixed.
