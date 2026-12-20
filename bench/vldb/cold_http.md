# Cold server processes with a warm page cache

Run [cold_http.py](cold_http.py) from the checkout on a dedicated Linux or
macOS host with Python 3.9+ and two release binaries built with
`--features server`. Use generated LUBM100 and WatDiv scale factor 100
datasets. The corresponding [evaluation generator](../eval/datasets.sh)
arguments are `lubm:100 watdiv:100`. Save the dataset receipts. A generator
version, seed or local dictionary can change the WatDiv data.

For example, with the generator output in `$DATA/datasets` and a fresh
`$work` directory, use the same immutable bases for both binaries.

```sh
"$A" build-disk "$DATA/datasets/lubm100.nt" "$work/lubm" --build-external
"$A" build-disk "$DATA/datasets/watdiv-sf100.nt" "$work/watdiv" --build-external
python3 bench/vldb/test_http_cost.py
RAYON_NUM_THREADS=4 python3 -u bench/vldb/cold_http.py \
    "$A" "$B" "$work/cold.json" --lubm "$work/lubm" --watdiv "$work/watdiv" \
    --blocks 3 --warm 5
```

Omit either store argument to run just one query. The checked queries are
[LUBM Q14](../lubm/q14.rq) with 795,970 rows and [WatDiv C3](../watdiv/C3.rq)
with 400,734 rows. Before timing each query, one disposable baseline server
drains it once and the driver checks the complete typed multiset using
`run_queries.canonical`. This also primes the operating system page cache.
Every measured response must match that body byte for byte, including row
order. A valid change to order or formatting will fail this strict check.

Each phase runs fresh processes in ABBA order for every block with
`serve --disk --cache-mb=6144 --no-stats`. No operating system caches are
dropped. The harness measures first use in a new server process. Page
residency depends on available memory. Each request uses a new loopback
connection. Wall time includes connection setup through the last body byte.
It excludes server launch, digest computation and typed validation.

* **Cold** starts answer exactly one request. Compare `first_ms` and
  `server_cpu_ms_per_request`. The latter includes process startup.
* **Warm** starts answer one first request followed by five more by default.
  Compare `warm_median_ms` per start. The raw `warm_ms` array excludes
  `first_ms`. CPU per request divides the lifetime CPU by all six requests,
  including the first one.

Use one server start as the analysis unit. For each phase and query,
compare A and B within the same block before combining blocks. Peak KiB
comes from Linux `VmHWM` before shutdown or macOS `wait4`. The raw
`wait4_peak_kib` on Linux can include memory inherited before exec.
