# Dependency change panels

Regenerate the 30 dependency states, every ticket and the exact three SPARQL forms with Python 3.11 or newer. The numeric seed is self-contained. Optional Git and Jena replays validate the source and reference results separately. [The report](REPORT.md) explains the workload, direction controls and limits.

## Reproduce locally

Run from this packet with a fresh `generated` directory name. The generator uses the Python standard library. It creates a new directory and refuses to reuse an existing one. Keep other files out of the generated directory.

```sh
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror kit.py generate generated
python3 -IBS -Werror kit.py verify generated
python3 -IBS -Werror test.py generated
(cd generated && shasum -a 256 -c ../REGENERATED.sha256)
```

The first manifest seals the packet. The second seals all 251 regenerated files. Generation and verification both rederive the answers by fixed-point edge extension over the exported RDF, check both breadth-first orientations against Warshall closure, verify the cover optima by a separate flow algorithm, and compare the ticket and query bytes to the sealed inventory. The tests also reconstruct each event lifetime and exercise cyclic graphs, including false and true self-pairs.

The three small seed tables carry 56 initial dependency edges, 310 later edge events and 30 chronological state rows. Each state row lists the active workspace package numbers and the two public input digests. Every package in this history has at least one incident edge. The decoder recovers the node set by incidence and checks its exact size. Transferring the numeric encoding to a history with isolated packages would require recording them separately.

## Original questions and denominator

Use `generated/inputs/work.nt` as one default graph without inference. It contains 5,108 direct dependency triples and 5,370 ticket triples. Run the 237 files in `generated/inputs/q` separately. Give engines only the graph and queries. Keep `generated/inputs/answers.json` and `generated/data` for validation. The 79 cases each appear in three forms.

| Form | Demand binding | Path clause | Slot term |
|---|---|---|---|
| v | VALUES with slot, x and y | `?x <p>+ ?y` | xsd:integer |
| t | Two ticket edges, x first | `?x <p>+ ?y` | Ticket IRI |
| i | Same two ticket edges, x first | `?y ^<p>+ ?x` | Ticket IRI |

Here p stands for the case's full dependency predicate IRI. Both ticket forms keep exactly the same projection, ticket patterns, variable names and ordering. Verification requires the full inverse text to equal one path rewrite of the direct text. A ticket node identifies a panel and a **slot**, including repeated endpoint questions. It has one x edge and one y edge under case-specific predicates. Zero-padded four-digit positions preserve numeric order under IRI sorting within each case. The answer has one binding per positive slot under a positive-length property path. Different witness paths do not add bindings. Dropping the slot after evaluation preserves the ordered bag of positive pairs.

Verify t and i using exact typed rows. For comparisons with v map the ticket IRI to its integer slot within the same case, preserving x, y and sequence. The raw slot terms differ. An absent row means false only after a complete successful query. The ticket predicates stay separate from the per-state dependency predicate.

`denominator.tsv` retains all 58 candidate review panels, including 21 empty panels, alongside the separate alternate and monitoring families. Its slots, hits and indirect columns are per form. Its query and returned-row columns span three forms. Empty panels receive no query, answer or duration. The active review denominator is 37 cases per form. The whole packet has 145 candidates, 66 empty and 79 active. Across the three forms, one complete execution has 237 queries and 4,623 ordered result rows. The three families overlap. Do not pool them as independent observations.

## Independent ARQ check

`arq.tsv` is a compact projection of the 237 reference answers from Apache Jena ARQ 5.4.0, checked against the independent closure. Each row gives a case, the original ordered positive slot numbers (a dash for none), and one SHA-256 per form. Each digest covers the ordered bindings array serialized with sorted object keys, compact JSON separators, ASCII escaping and no trailing newline. Verification checks the head projection separately and preserves every RDF term's lexical form and datatype. The projection permits deterministic comparison. It alone cannot establish the provenance of the original run.

For an independent replay use JDK 21 and a local Jena 5.4.0 classpath in JENA_CP. Select a fresh results directory outside `generated`. The optional Java program consumes only the graph and the sealed queries. It writes one SPARQL Results JSON file per query using the matching basename.

```sh
python3 -IBS -Werror kit.py verify generated
java -cp "$JENA_CP" --source 21 ArqReplay.java generated results
python3 -IBS -Werror kit.py arq generated results
```

The final command also checks a separate engine's results in the same layout. It requires exactly 237 JSON files including empty answers, head variables slot, x, y in order, exact integer and IRI terms, and every expected binding in order. It rejects duplicate object members. The caller must separately require successful execution.

## Optional public history check

Set REPO to an existing local TripleLight repository containing the complete first-parent history of published revision `dfed40a4b6f65d7f109c44a122fcd141de81d9ec`.

```sh
python3 -IBS -Werror kit.py git "$REPO"
```

Only Git log and show are used. The fixed revision is traversed oldest-first along its first parents for edits to the root Cargo.lock. Each of those 30 revisions supplies its root Cargo.lock and Cargo.toml blobs. Author details and commit messages are never requested. The generator disables lazy fetching and replacement objects, checks the state count, and requires exact equality with every data file regenerated from the numeric seed. No source checkout, Cargo command or package download is needed.

## Data model

Package identity is the exact lockfile tuple of name, version string and source string. Missing source uses the empty string. A dependency reference must identify one package in its own lock by name, name and version, or all three fields. This preserves coexisting versions and source changes. Differences in the abbreviated spelling of a reference disappear on resolution. All version strings are opaque.

The first 144 numeric IDs are one-based ranks of distinct tuples in lexicographic order over all states. The next 30 predicate numbers follow chronological lock order. Consumer x depending directly on supplier y in state p produces precisely one triple.

```text
<urn:tl:node:x> <urn:tl:predicate:p> <urn:tl:node:y> .
```

The lowercase placeholders above stand for decimal IDs. Only numeric identities and public content digests are exported for packages and states. The public history plus rank rule can recover each assignment. This is pseudonymization, with no claim that the ranking hides public dependency information.

For this history the root package is a workspace member, and additional members have registered paths in the workspace dependency table under the declared member glob. The generator distinguishes the excluded patched local dependency and rejects an unaccounted local package or an unknown workspace layout. An excluded dependency can still appear as a graph vertex. This membership rule is specific to the pinned history. A transfer to another workspace must first validate its own membership rules.

## Ticket construction

The oldest lock is the baseline. Transition i compares consecutive lock states i−1 and i. Remove events are edges only in the earlier graph and add events are edges only in the later graph. Assign zero-based event numbers chronologically, removals before additions, then by numeric consumer and supplier. Updating a package version or source can change every incident edge even when its name stays the same. The exercise concerns edits to resolved dependency references.

* **Review** uses the old graph for each removal and the new graph for each addition. For every event with supplier v ask (x,v) for every workspace member x of that graph, in numeric order. Group each action into one panel. Multiple changed edges to the same supplier produce multiple tickets. Keep every ticket and self-pair.
* **Alternate** uses the opposite graph for the same event (u,v), only when both exact packages exist there. An addition asks whether u could already reach v. A removal asks whether u can still reach v. This graph lacks the edited direct edge. Every positive must traverse at least two edges.
* **Monitor** operates after each transition. Start with that transition's addition review slots. Append one (u,v) check for each standing removal ticket in original ticket order. A removal starts a check immediately while both packages exist. Retire it permanently when an endpoint disappears or the direct edge returns. Another removal can open a new ticket. This eligibility rule uses only information available through the current state.

Each panel numbers its own slots from zero. No answer or traversal cost selects or excludes a panel. The panel table includes empty groups. The three families overlap and must be reported separately.

## File map

All tables are tab-separated ASCII with one header. Files below are relative to the generated `data` directory.

| File | Contents |
|---|---|
| history.tsv | Predicate order, counts, zero-based byte offset and SHA-256 of the two input blobs |
| packages.tsv | Each present package and its workspace membership, including any isolated terms |
| graph.nt | All direct triples, ordered numerically by predicate, consumer and supplier |
| pairs.bin | The same graph in compact slices for non-SPARQL readers. Read exactly 16 × edges bytes at the history offset as little-endian pairs of u64 IDs |
| events.tsv | Each removed or added direct reference |
| panels.tsv | All candidate cases, family, transition, action, predicate and slot count |
| roster.tsv | Every requested pair in order, including its source ticket |
| queries.tsv | One VALUES query per nonempty case |
| truth.tsv | Boolean and shortest positive distance by case and position. Zero distance marks an unreachable pair |
| costs.tsv | Each anchor's forward and reverse row and arc counts under the full-expansion model |
| plans.tsv | Per-panel totals, optima and anchor witnesses. A dash is an empty anchor set |
| summary.json | Family totals and distance histograms |

Supply only graph and request inputs to an implementation under test. Reserve truth, costs, plans and summaries for validation and analysis.
