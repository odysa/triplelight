# Opt-in reductions for anchored SPARQL paths

A basic graph pattern can produce thousands of bindings of the same vertex. Testing a path once per row wastes work. Deduplicating the input or treating every path as Boolean can silently change its answer.

Set `TL_PATH_REDUCE` before starting the process. Unset it for the existing plan. Unrecognized values leave the experiment off. The first applicable join reads the switch once.

| Value | Eligible shape | Reused work | Preserved result |
| --- | --- | --- | --- |
| `chain` | A bound key with a fixed goal and a path of the form `(A/B*)+` or `(A/B*)*` after orientation | Test one compulsory A step, then share reachability under A or B. Remember the most recent guard and memoize expensive guards. | Boolean selection on each input occurrence. Only the star admits equality without a step. |
| `group` | Two links `?x p ?y . ?y q ?z` with a fixed-end membership test on z | Seek distinct y in POS, test q once per group and expand subjects only if endpoints survive. | All (x,y,z) witnesses, restored to the order of the admitted two-link plan. |
| `power` | Up to three star spokes with distinct variable leaves and a finite alternative to a constant, optionally with a unary path | Traverse a trie from the constant, sharing suffixes. Merge equal intermediate IDs by summing weights. Probe spokes at surviving centers. | One copy per witness, including repeated branches and distinct intermediate vertices. A unary closure filters without adding copies. |
| `all` | Try the eligible reductions in the order chain, power, group | Only a successful attempt supplies an answer. | The existing path evaluator handles a decline. |

In the first row, a positive word starts with A. Each later A can start a block and each B extends that block. Conversely any word of one A followed by a sequence of A and B can be split at its A steps. This explains why a known negative for the larger closure can reject a key, while a known positive still needs the first hop.

The entry point requires a singleton empty input binding, a nonempty basic graph pattern and no embedded triple terms in that pattern. Forced wide-table evaluation bypasses all three reducers. Dictionary lookup, plan selection and execution share one cancellation and refusal boundary per attempt. Grouping checks the lead edge against the plan before changing read order. Weighted evaluation respects a supplied planner order. When the ordinary planner uses a sample, it samples before filtering. These details matter for reproducible slices.

## Why a rejected group needs no subject scan

Use POS on p to enumerate distinct y values. For each y, probe PSO on
(q,y) and apply Boolean membership to its z values. A group with no
surviving z contributes no rows for any x. For a surviving group, fill
the staged rows with the first subject and copy the same endpoints for
each later subject. Sorting the completed rows by (x,y,z) restores the
ordinary producer order, including multiplicity under projection. A
refusal before the final end check discards every staged row.

For P outer triples, G distinct middle keys and K emitted rows, let J
count the inner successor requests including ends. An outer row scan
charges P + J logical steps. Key seeks need at most G + 1, then the
same J and at most two more steps per emitted row. The last bound holds
because every expanded subject contributes at least one row, and every
productive group has at least one subject. Maximal IDs may terminate
without an extra end probe. The bound concerns charged requests, not
block reads or elapsed time. A dense series of singleton groups can
make the seek strategy more expensive.

## Resource limits and fallback

* Before resolving path names, speculative work declines negated sets and path expressions larger than 128 syntax nodes combined.
* The guarded chain allows 2²³ first-hop seek credits across the probe. A key needs at least 32 credits to enter the table beyond the single recent entry.
* Grouping charges both outer prefixes and inner successor requests against 2²³ steps, even when no row is accepted. At most 65,536 rows and 8 MiB of estimated row storage are staged. The prefix counter includes middle key seeks and productive subject requests, including ends. The tests counter counts inspected objects. The allowance also pays for inner end requests. Membership has a separate budget.
* Each of those two operators has a separate allowance of 2²⁴ seek credits for the inner reachability search. Each request debits one credit per oriented arm even if an early hit avoids a seek. Reusing a cached verdict costs no seek credits. When the caller supplies no memory budget, the membership proof uses a local 64 MiB allowance.
* The finite alternative admits at most 16 words and 32 trie states. Preimage and spoke requests share a limit derived from the smallest unfiltered spoke cardinality, capped at 2²¹ steps. The optional closure meters its own successors, including ends. The row buffer has a separate cap of 262,144 rows and 64 MiB of estimated row storage.

These limits govern specific structures or operations. They do not bound total process RSS or time. Failure to prove eligibility, a work limit, checked overflow or a speculative budget refusal discards the attempt. The ordinary evaluator resumes with its original input. Cancellation and storage errors propagate. A fallback can cost more than the ordinary plan alone. Set `TRIPLELIGHT_TRACE_PLAN=1` for diagnostic strategy names. A reducer that starts work and declines reports a separate decline event. Shape checks may return before the trace starts. An interrupted or failed evaluation does not publish a result. Measure timings separately from traces.

## Property path checks on a synthetic RDF graph

This suite checks 57 SELECT queries and 511 answer rows on one 120-triple default graph. Python 3.9 or newer and its standard library suffice for the independent oracle. No database, network access or private inputs are needed. The optional engine checks use an existing local executable or Jena installation.

### Reproduce the answers

Run these commands in this directory. Choose a fresh directory for each generation.

```sh
python3 -B suite.py selftest
python3 -B suite.py generate packet
python3 -B suite.py check packet/expected
```

Generation writes the N-Triples graph to `packet/graph.nt`, one name and query per tab-separated line to `packet/requests.tsv`, and one SPARQL Results JSON file per query to `packet/expected/`. To check another implementation, put its answers in a separate directory as `<name>.json` and run `python3 -B suite.py check answers`. Missing or extra JSON files fail the check.

### Graph and cases

[packet.py](packet.py) publishes every edge and query. In its 83-line data table, a line `S P O1 O2` means the triples `S P O1` and `S P O2`. Expand each name under `http://example.org/network/`. Those lines give 106 triples. Each of the ten `parent` edges contributes one explicit reverse `child` edge. Four language-tagged labels complete the graph. No inference is applied.

| Family | Cases | What a small example shows |
| --- | ---: | --- |
| Guarded chain | 15 | In `chain.bag`, each block must start with a move. A seed with only a connection to the goal fails. Both and Direct each occur twice through different tickets. Multi and Two occur once each. |
| Grouped chain | 14 | In `group.bag`, works can share an author and each author can match several kinds. WorkA contributes 5 rows, WorkB 3, WorkC 2 and WorkE 1. Multiple parent paths to Root still count once per kind. |
| Finite alternatives | 18 | In `power.bag`, TeamA reaches State directly and through three office values, including State itself by a self-loop. Its two members give 8 rows. TeamC gives 2 and TeamE 1. Repeating the direct branch in `power.repeated` gives 6 rows in total. |
| Controls | 10 | Variants include a free endpoint, a required positive tail, aliasing, another join driver, a nonfinite alternative and 17 repeated branches. |

### Independent evaluation

[oracle.py](oracle.py) evaluates only the syntax emitted by this generator. Each property maps a pair of RDF terms to its occurrence count. An inverse transposes that map. Alternatives add counts, including repeated branches. A sequence from x to z sums `left[x,y] * right[y,z]` over intermediate values y. For `+` and `*`, the evaluator follows edges from each possible start and records each reachable endpoint once. Positive reachability starts with one hop so a cycle can return to its start. The star also includes the identity. The domain includes graph subjects, objects and the pattern's fixed endpoints.

The oracle joins these relations in textual order and keeps every compatible occurrence. An unmatched OPTIONAL preserves the input once with the new variable unbound. Projection can therefore create repeated rows. DISTINCT removes duplicates after projection. COUNT(*) counts occurrences. Six queries sort by all projected IRI keys, with ties only between identical results. Three of those take a slice. None combine DISTINCT with slicing.

[suite.py](suite.py) compares the six ordered sequences directly and the other 51 as bags. It checks projection order, RDF term kind, exact lexical value, datatype, language tag and omitted bindings. Duplicate JSON keys fail. Seven mutation checks exercise ordering, multiplicity, unbound variables and literal identity. Three more checks reject duplicate keys, a wrong projection and a null binding.

The script pins the graph, query file and a canonical answer digest from strict Apache Jena ARQ 5.4.0. In query-file order, hash the case name, a tab, comma-separated projected names and a newline, then each binding as compact JSON with sorted keys and a newline. Sort the binding strings only for unordered cases. The independent Python answers must also match that digest.

### Check TripleLight

Set `TL` to a local TripleLight executable with the experimental reducer switches.

```sh
python3 -B suite.py run "$TL" off chain group power all
```

Each query runs in a fresh process with serial graph loading and one Rayon thread. The runner clears inherited experimental switches and turns on plan tracing. The off mode leaves `TL_PATH_REDUCE` unset. Enabled target queries must report the corresponding successful physical strategy. A decline followed by an ordinary evaluation does not count as an admission. Controls may contain eligible inner joins. For example, the inner group in `control.group-two-paths` can produce 11 rows before the outer test leaves 10. The runner lists such admissions separately. This is a correctness check. It does not measure performance or exercise optimizer statistics.

### Optional independent ARQ replay

Use JDK 21 and a local Apache Jena 5.4.0 distribution with `JENA_HOME` pointing to its root. Generate `packet` first. Use a fresh `arq-results` directory name.

```sh
javac -cp "$JENA_HOME/lib/*" PathChallenge.java
java -Xmx128m -XX:ActiveProcessorCount=1 -cp ".:$JENA_HOME/lib/*" PathChallenge packet arq-results
python3 -B suite.py check arq-results
```

[PathChallenge.java](PathChallenge.java) loads the local N-Triples file into a same-term model and uses the SPARQL 1.1 grammar. The driver reports its strict setting, optimizer and value-extension flags. The reference settings are `strict=true optimizer=false valueExtensions=false`. The check validates every status entry and the result files against the Python evaluator and frozen digest.
