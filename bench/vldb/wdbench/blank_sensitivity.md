# Separate path-first sensitivity

The [primary study](blank_reference.md) preserves the original query bytes.
This diagnostic asks whether a different SPARQL expression can produce a complete
typed bag for each of the 14 object-anchored path cases with independent counts
and previous worker blank-node rejections. Their registered lengths total
328,318 rows. No result from this experiment becomes a primary reference.
Agreement on a rewrite cannot validate an implementation of the same rewrite
in another engine.

## Bag equivalence in the registered fragment

Write `B` for one to three ordinary triples, starting with a subject `?x1`.
The path `P` has a fixed IRI endpoint `t` and one of the registered forms
`p/q*`, `p/q+` or `p*/q*`, with IRI links. The strict recognizer accepts only
a single SELECT-star group with that anchored path as its final conjunct.
There is no OPTIONAL, filter, aggregation, dataset clause, hidden blank-node
pattern, DISTINCT, order or slice.

```text
Original   SELECT * WHERE { B . ?x1 P t . }
Alternate  SELECT * WHERE { { SELECT * WHERE { ?x1 P t . } } B . }
```

Both expressions use the same default graph. The only visible path variable
is `?x1`. Expanding the sequence introduces a fresh intermediate variable
that cannot occur in `B`. Let `m(x,h)` be the path multiplicity for a source
term `x` and hidden intermediate `h`, including all zero-length cases of a
star. For each visible binding `b` of `B` containing `?x1 = x`, let `n(b)` be
its multiplicity.

* The original joins and then projects away the hidden variable, yielding
  `sum_h n(b) × m(x,h)`.
* The subquery first projects the path onto its only visible variable using
  bag semantics. The outer join yields `n(b) × sum_h m(x,h)`.

Distributivity gives equal multiplicities for every binding. Terms, including
graph blank nodes, remain in the same graph scope. No operator changes the
path meaning or removes duplicate visible sources reached through distinct
intermediates. The rewrite changes syntax only. ARQ remains free to choose
its physical evaluation order.

The [registration](../../results/wd-blank-sensitivity/registration.json) binds
both byte digests for every query and the original evidence roster. The three
controls have historical Jena bags of lengths 0, 11 and 3,216. The small tests
also exhaust 256 pairs of binary relations, including blank sources and
repeated projected matches.

## Reproduce

Use the [same private graph, JDK, libraries and shell variables](blank_reference.md#collect-on-a-local-posix-host)
as the original experiment. `PRIMARY` refers to its completed capture. Use
a separate, fresh directory for the alternate forms. Collection can run
independently. The final comparison requires both captures.

```sh
SENS="$WORK/blank-path-first"
PRIMARY="$WORK/blank-original"
python3 -B -m bench.vldb.wdbench.blank_sensitivity register "$CHECKOUT" |
  cmp - bench/results/wd-blank-sensitivity/registration.json
WDBENCH="$CHECKOUT" python3 -B -m unittest bench.vldb.wdbench.test_blank_sensitivity
python3 -B -m bench.vldb.wdbench.blank_sensitivity collect "$CHECKOUT" "$SENS" \
  --store "$HDT" --index "$FOQ" --tool "$tool" --heap-mb 4096
python3 -B -m bench.vldb.wdbench.blank_sensitivity verify "$CHECKOUT" "$SENS"
python3 -B -m bench.vldb.wdbench.blank_sensitivity verify "$CHECKOUT" "$SENS" \
  --primary "$PRIMARY" > "$WORK/blank-comparison.json"
```

The mapped worker, budgets, control gate, length checks and isolated-blank
rules are the same as in the primary study. `samples.jsonl` records the digest
of the actual transformed query. `observations.json` contains a status per
target and a digest for each complete eligible bag. The comparison reports all
14 outcomes, including paired agreement or disagreement, original only,
path first only, and neither. A one-sided completion establishes no cross-check.
Any disagreement keeps both digests and returns exit code 2. No runner
reference is exported. Retain both original and alternate ledgers.
