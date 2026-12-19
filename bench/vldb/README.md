# Reproducing the development measurements

Use a dedicated Linux host and fresh directories. The deterministic workloads in
`workload.py` stress specific operators. The names describe pattern families.
For generator datasets, use [the evaluation scripts](../eval/) and pass a
directory of SELECT queries such as `bench/lubm` or `bench/watdiv` instead.

## Build, verify and measure over HTTP

Run from the root of a checkout. Save each revision's binary separately. The
example uses the current revision and the synthetic BSBM-like cases.

```sh
cargo build --release --locked --features server --bin triplelight
bin=target/release/triplelight
work=$(mktemp -d)
python3 bench/vldb/workload.py "$work/input"
(cd "$work/input" && wc -l *.nt && sha256sum *.nt)
time "$bin" build-disk "$work/input/bsbm.nt" "$work/base" --build-external
find "$work/base" -type f -printf '%s\n' | awk '{n+=$1} END {print n}'
time "$bin" verify "$work/base"
python3 bench/vldb/run_queries.py synthetic:bsbm "$work/http.json" \
    --binary "$bin" --store "$work/base"
```

Repeat for `lubm` and `watdiv`. Compare the input checksums with
[the receipts](../results/vldb-wave11/inputs.txt). For the format comparison,
build each revision's own store. Alternate A and B three times for verification
and for statistics. Use `serve STORE PORT --disk --cache-mb=6144` for the latter,
record the time in the server's `statistics ready after` message and stop that
server before launching the next. Check old-store reads with the new binary too.

The HTTP driver starts a single server with statistics off by default. Pass
`--stats` to wait for statistics. It times a loopback POST through the final
response byte, including connection setup. It retains two warm-up times, five
timed samples by default, the median of the latter and Linux process peak RSS
so far. Each distinct body is decoded outside timing. The SELECT checker sorts
variable names and compares typed bindings, preserving duplicates and unbound
positions. It keeps row order for the supplied ORDER BY cases, whose sort keys
break ties. It assumes deterministic SELECTs with stable blank node labels.
Queries with nondeterministic results, order ties or blank node renaming need a
different oracle. A digest difference is grounds to investigate the answers.

Wave 11's original format test used an earlier digest on the first warm-up.
It starts SHA-256 with Python's `json.dumps(head["vars"]).encode()`. For each
binding it forms a tuple of bound entries in projection order, each a tuple of
variable, type, value, datatype and xml:lang, with missing suffixes set to the
empty string. It sorts those row tuples and hashes their Python `repr` in UTF-8
followed by a newline each. Compare digests within the same protocol only.

For a **dedicated disposable** QLever server on loopback, substitute
`--qlever http://127.0.0.1:7001/` for the binary and store. The driver clears the
complete QLever result cache and checks that every cache counter is zero before
each request, outside the measured interval. Filesystem caches remain warm.
