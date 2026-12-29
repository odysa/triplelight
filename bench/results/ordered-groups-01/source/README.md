# Rebuild the ordered dependency reviews

For each changed dependency, which local packages could reach its supplier in the corresponding release? A supplier can recur across many changes. A path decision can be reused, but each matching change still needs its own event and position in the result.

[generate.py](generate.py) recreates the queries without any downloads. With 24 public lockfiles it also builds the default graph and computes ordered reference answers by traversal, independently of either SPARQL engine. The [experiment](../README.md) uses the 40 whole actions. Its four equivalent spellings per action are paired observations.

## Start with the exact queries

Run the commands here from this directory. Use Python 3.12 and a fresh scratch directory. Keep failed runs and their logs. The Python tools only read local files.

```sh
set -eu
umask 077
run=$(mktemp -d)
printf '%s\n' "$run"
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test_source.py
python3.12 -IBS -Werror generate.py queries "$run/text"
```

The output includes 160 ASCII files in `text/inputs/q` and the roster in `text/inputs/requests.tsv`. Each line is a key, tab, query and LF. Each `.rq` retains the final LF. For example, `i-review-deno-01-add.rq` is 245 bytes with SHA-256 `e030ebf763027d103b93d5a3c57111f4c9cd61c5a0146e254270ea4367ee6d9a`.

```sparql
SELECT ?action ?event ?x ?y WHERE { ?action <urn:tl:select:0011> ?g . ?g <urn:tl:member> ?event . ?event <urn:tl:supplier> ?y . ?g <urn:tl:locals> ?set . ?set <urn:tl:local> ?x . ?y ^<urn:tl:predicate:3092>+ ?x . } ORDER BY ?action ?event ?x ?y
```

## Supply the graph inputs

[locks.tsv](locks.tsv) identifies each public root `Cargo.lock` by repository, tag, byte length, SHA-256 and Git blob ID. Use local copies named `00.lock` through `23.lock` in that order, or retrieve them with the optional shell loop below. The tag locates the file. Every byte must match the recording, even after a tag moves. The generator parses the supplied files as TOML. This directory distributes the metadata and code only.

```sh
mkdir "$run/locks"
python3.12 -IBS -Werror generate.py urls > "$run/urls.tsv"
while IFS="$(printf '\t')" read -r file url
do
    curl --fail --silent --show-error --proto '=https' "$url" > "$run/locks/$file"
done < "$run/urls.tsv"
```

The remaining steps work offline once the files are present. The [parent replay](../replay.py) compares the generated graph, query bytes and reference checks with the recorded evidence.

```sh
review="$run/review"
python3.12 -IBS -Werror generate.py build "$run/locks" "$review"
python3.12 -IBS -Werror generate.py check "$review"
python3.12 -IBS -Werror ../replay.py --self-test --source "$review"
```

| File under `review/inputs` | Bytes | SHA-256 |
|---|---:|---|
| `work.nt` | 15,078,352 | `43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4` |
| `requests.tsv` | 42,400 | `f84633bb32a59461d749bca3b94025de07a606723efa872fecc998cc913ee0fa` |
| `checks.tsv` | 14,521 | `fd52ba5b6e0d6a04d7423c18ce90dcbc5245ea451e5fc479ce6092c98ba861d4` |

Packaging checks regenerated these hashes in memory from the previously recorded numeric states. Synthetic lockfiles exercised the decoder and numbering. No fresh download or engine rerun was part of that check. Use the pinned public files above to verify the source decoding end to end.

## What the graph represents

The sample deliberately takes six tags each from uv, Deno, Rust and ripgrep. Five adjacent changes in each repository give 20 transitions. For every transition the drop action tests the removed edges on the old state, then the add action tests the inserted edges on the new one. Package identity is the one-based sorted rank of the repository position, exact name, version and source string or empty string. All 3,084 identities participate in numbering. A local package has no source field. Keep isolated locals. Dependencies form a set of directed consumer-to-supplier edges. This describes the lock metadata, including version changes. It makes no platform, feature-selection or manifest assumptions.

Dependency spellings use the name, then version when needed, then source for competing records with the same name and version. A Git reference can omit its fragment. The omitted source in a collision selects a unique local record only when every competing source is explicitly referenced in the same file. This convention matters in Rust 1.88.0 and 1.89.0. The sensitivity analysis removes both signs of Rust transitions 04 and 05, leaving 36 actions, 837,763 candidates and 426,622 matches per spelling. Keep all 40 actions primary. No Cargo resolver or package code runs during reconstruction.

For state `j` starting at zero, predicate `P` ends in `3085+j`. Predicate `Q` ends in `3109+j` and stores the exact reverse. These 98,382 triples and 159,646 auxiliary triples share one default graph. Assign one event to each changed edge, ordered by action, consumer and supplier. Each selector joins an event list to the active local roster. The graph also retains 2,368 historical slice selectors so that the stored graph stays identical. The measured requests use only the 40 whole selectors.

| Form | Path with local `x` and supplier `y` |
|---|---|
| t | `?x P+ ?y` |
| i | `?y ^P+ ?x` |
| r | `?x ^Q+ ?y` |
| s | `?y Q+ ?x` |

A positive path requires at least one edge. Several walks for one slot yield a single answer. Separate events with equal endpoints survive separately. Across 18,108 events, one spelling tests 1,202,053 slots, representing 442,307 distinct endpoint pairs summed within actions and 587,273 matching slots. The 160 requests together return 2,349,092 rows per pass. Each digest covers the exact ordered ASCII IRI values for `action event x y`, separated by tabs, one LF per row, without angle brackets or header. The fixed-width numeric suffixes make the lexical order identical to event order followed by ascending local ID.

## Repeat the independent reference

Use a local JDK 21 and put the 39 jars in [arq-classpath.sha256](arq-classpath.sha256) in a flat directory named by `JARS`. Set `JAVA_HOME` to the JDK. The classpath command verifies each jar and includes only those files. The retained [launcher](ActionReplay.java) loads the graph once in Apache Jena ARQ 5.4.0, enforces strict SPARQL 1.1 with optimization and value extensions disabled, and sets a 180-second query timeout. It checks the projection, IRI types, strict result order, counts and hashes as it reads each answer.

```sh
cp_arq=$(python3.12 -IBS -Werror generate.py classpath "$JARS")
if "$JAVA_HOME/bin/java" -Xms64m -Xmx2g -Xss4m -XX:ActiveProcessorCount=1 \
    -cp "$cp_arq" ActionReplay.java "$review/inputs" "$run/arq" \
    > "$run/arq.log" 2> "$run/arq.err"
then
    printf '0\n' > "$run/arq.exit"
else
    rc=$?
    printf '%s\n' "$rc" > "$run/arq.exit"
    exit "$rc"
fi
printf '%s  %s\n' 34c4c66235145391a1dcd4c95181c93b7b451e8fd936718df8e72a7d7ca4dd1b \
    "$run/arq/status.tsv" | shasum -a 256 -c -
```

The recorded reference used JDK `21.0.1+12-29` and completed all 160 queries. Preserve the launcher exit, logs, `status.tsv` and `complete` marker together. Any nonzero exit or incomplete roster is a failure.

## Check both TripleLight interfaces

These one-query checks verify answer semantics. To reproduce the measured treatments, use the revision, schedules, worker settings and diagnostic traces in the [experiment](../README.md). Successful answers alone cannot verify that an experimental operator actually ran.

With the default Cargo target directory, build the CLI and embedded example from the repository, ingest the graph once and verify the immutable snapshot. [observed-store.sha256](observed-store.sha256) records the six files used by the experiment. Compare them before claiming byte-identical storage. Keep a record of any difference across builds.

```sh
root=$(cd ../../../.. && pwd)
bin="$root/target/release"
cargo build --manifest-path "$root/Cargo.toml" --locked --release --features server \
    --bin triplelight --example embedded_bench
"$bin/triplelight" build-disk "$review/inputs/work.nt" "$run/store" \
    --build-external --orders=4 --parallel-load=1
"$bin/triplelight" verify "$run/store"
key=i-review-deno-01-add
rq="$review/inputs/q/$key.rq"
```

For embedded Rust, use a writable store over a fresh copy of that base. Capture both passes, including their result bodies. The checker consumes the framed stream, verifies each index, pass and row count, and rejects extra bytes. To check an entire session, pass its ordered list of `.rq` files to the worker and the corresponding ordered list of keys to [compare.py](compare.py).

```sh
mkdir "$run/embedded"
cp -R "$run/store" "$run/embedded/base-0"
printf 'base-0\n' > "$run/embedded/CURRENT"
env -i PATH="$PATH" LANG=C RAYON_NUM_THREADS=1 BENCH_CACHE_MIB=128 \
    TL_EXPORT_PIPE=1 TL_BRIDGE=bits-few \
    "$bin/examples/embedded_bench" "$run/embedded" ids passes "$run/export" "$rq" \
    > "$run/ids.bin" 2> "$run/ids.err"
python3.12 -IBS -Werror compare.py "$review" ids "$run/ids.bin" "$key"
```

For HTTP, start the following server in a separate terminal with `run` and `bin` set to the same absolute directories. Use an available loopback port and wait for the statistics-ready message.

```sh
cp -R "$run/store" "$run/http"
env -i PATH="$PATH" LANG=C RAYON_NUM_THREADS=1 BENCH_CACHE_MIB=128 \
    TL_EXPORT_PIPE=1 TL_BRIDGE=bits-few \
    "$bin/triplelight" serve "$run/http" 7878 --disk --cache-mb=128
```

From the original terminal, post the query including its trailing LF, save the response and check it. Stop the server after the check.

```sh
code=$(curl --silent --show-error --max-time 120 --output "$run/http.json" \
    --dump-header "$run/http.headers" --write-out '%{http_code}' \
    -H 'Accept: application/sparql-results+json' -H 'Connection: close' \
    --data-urlencode "query@$rq" http://127.0.0.1:7878/sparql)
test "$code" = 200
grep -i '^Content-Type: application/sparql-results+json' "$run/http.headers"
python3.12 -IBS -Werror compare.py "$review" body "$run/http.json" "$key"
```

Both checks require the ordered typed digest in `checks.tsv`. They print the query key, row count, raw body size and SHA-256. For this example expect 18,271 rows. Compare the final two fields with [answers.tsv](../answers.tsv) to check byte identity separately. Alternate JSON spacing can change the body digest while preserving all answers. These tools are for verification on the fixed workload and can hold one decoded JSON response in memory. Keep them outside the timed query.
