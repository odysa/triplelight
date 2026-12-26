# Direct integer SUM and AVG diagnostic

This retrospective check compares two modes of the same local development
build against Jena ARQ 5.4.0. It reuses the [120 generated challenges](../README.md)
and adds [28 SELECTs and three direct division controls](inputs.json). Run
the frozen check with Python 3.11+ from the repository root. No database,
JDK, private file or network connection is needed.

```bash
s=bench/vldb/value_study/stress
w="$s/wide"
python3 -B "$w/wide_check.py" --details
python3 -B -m unittest discover -s "$w" -p test_wide.py
```

| Group | Paired | Applied | Default matches | Diagnostic matches | Gained | Lost | Both different |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Integer | 60 | 60 | 40 | 60 | 20 | 0 | 0 |
| Double | 60 | 0 | 0 | 0 | 0 | 0 | 60 |
| Extra | 28 | 14 | 14 | 23 | 9 | 0 | 5 |

All 74 fallbacks preserved the default typed bag. Five extra fallbacks
still differ from ARQ. They are `arithmetic-overflow`, `mixed-decimal`,
`mixed-double`, `outer` and `outside-i64`. No paired case was incomplete.
A gain requires a default mismatch and a diagnostic match. A loss reverses
that transition. Both comparisons use strict RDF lexical forms, types,
unbound positions and multiplicities, ignoring row order.

The opt-in `--wide-integer-aggregates` mode accepts only terminal,
directly projected SUM and AVG over one unkeyed group with the same
arithmetic argument and DISTINCT policy. The ordinary evaluator must
produce a signed 64-bit integer for every input. DISTINCT uses evaluated
RDF terms. The mode materializes rows, accumulates in checked i128 and
emits typed results at the projection boundary. It preserves terminating
decimal averages and rounds recurring ones to 24 places. Raw IDs, memory
budgets, empty groups, errors, mixed numeric kinds and expressions consuming
the aggregate remain on ordinary operators. These observations apply to
the registered legacy image and source revision.

The separate ARQ divisions use numerators 1, 3 and −3 over 2²⁵. Each
quotient ends in 5 at the 25th fractional place. The checker derives its
exact decimal spelling from the numerator times 5²⁵ over 10²⁵. The Rust
arithmetic tests at the registered revision use the same limits. These
three direct divisions have no CLI pair and contribute no AVG wins.

## What the evidence covers

The [registration](registration.json) binds the parent registration, the
[case table](cases.tsv), [additional response dictionary](bodies.json)
and query bytes. The table uses SHA-256 prefixes for response IDs. The
checker verifies full wire digests and typed signatures and reconstructs
the original paired comparison digest. The 120 default bodies are
byte-identical to the parent's `main` bodies. Each decision came from
the single stderr label recorded by the original driver. The diagnostic
ran on a copy of the six-file `main` store with one query thread.

The source tree was committed after collection. The original driver
did not hash the executable. The registered revision identifies the
source and the output transcript establishes internal consistency.
Neither authenticates that historical binary. The ARQ class digest
matched the parent's class. The [ordered 86-JAR inventory](../classpath.sha256)
is shared. The offline check verifies its ledger digest. Use the classpath
gate below to verify the actual JARs.

## Optional local reruns

For a paired rerun, supply an existing CLI, its full revision and a fresh
directory below `$work`. The collector verifies a fresh four-order build
against all six registered image digests, hashes the executable before and
after, and saves both outputs per case with their statuses in a private
directory. A different image or failed build stops collection.

```bash
python3 -B "$w/rerun.py" "$work/paired" --binary "$binary" --revision "$revision"
python3 -B "$w/wide_check.py" --check "$work/paired" --details
```

Both commands return nonzero on drift. Run the second command even after
a changed answer. `changed` counts pairs with any changed typed signature
or decision relative to the frozen pair. Failed calls, malformed replies
and invalid decisions are incomplete. Missing files or altered hashes
invalidate the capture. Keep the receipt digest separately. Replay
checks the supplied revision's format and cannot establish its provenance.

To rerun ARQ independently, supply a local JDK 21, an existing classpath
file `$cp_file` in the [parent order](../README.md) and a private work
directory. The fresh ARQ comparison covers all 151 queries.

```bash
set -euo pipefail
umask 077
python3 -B "$s/challenge.py" --classpath "$cp_file"
python3 -B "$w/wide_check.py" --write-inputs "$work/oracle"
mkdir "$work/classes"
cp_jena=$(cat "$cp_file")
"$JAVA_HOME/bin/javac" -proc:none -cp "$cp_jena" -d "$work/classes" "$s/../ArqAnswers.java"
"$JAVA_HOME/bin/java" -Xmx700m -XX:ActiveProcessorCount=1 -cp "$work/classes:$cp_jena" \
    ArqAnswers "$work/oracle/source.nt" "$work/oracle/jena" "$work/oracle"/*.rq >/dev/null
python3 -B "$w/wide_check.py" --jena "$work/oracle/jena"
```
