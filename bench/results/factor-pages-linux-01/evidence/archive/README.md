# Bounded WDBench pages on the retained Wikidata snapshot

These are bounded derivatives of WDBench multiple_bgps/155 and
multiple_bgps/158. The retained four-index store contains 1,253,567,798
triples. The unbounded joins have 3,798,059,560,441 and 368,869,491 logical
rows. No measured call requests the full output.

Seven arms compare stock, a candidate with its flag unset (off), and
the same candidate with scan (on), rank, adaptive, profile and suffix
access. Labels describe the requested strategy. A diagnostic records
the reader actually selected and its work counters. The three APIs are
Rust IDs, Rust owned values and production loopback HTTP. All timings
are serial, with one request in flight. The order, boot and any external
cache treatments belong to this campaign only.

## Offline verification

Use Python 3.12 or 3.14 from the companion seven-arm measurement kit.
Supply the SHA-256 of `observations.json.gz` recorded independently when
the archive was released. The report directory must be new.

```sh
python3.12 -IBS -Werror public.py --ledger "$ARCHIVE/observations.json.gz" \
    --sha "$OBSERVATIONS_SHA" --out "$REPORT"
for FILE in summary.json work.csv failures.csv latency.csv blocks.csv pairs.csv
do
    cmp "$ARCHIVE/$FILE" "$REPORT/$FILE"
done
```

The packet is canonical JSON in gzip. It retains all assignment indices,
both possible ordered answer and multiset digests per page, individual
request durations, failures, worker resource counters and diagnostic work.
The verifier checks the registered query identities, orientation digests,
admission, timing boundaries, clock ordering and all paired calculations.
Each successful answer commitment covers the IRI triples in x1, x2, x3
order, including duplicates. The ordered digest is SHA-256 of compact JSON
of the rows with a trailing newline. The bag digest sorts those rows first.
No lexical result values, local file names, host names, hook payloads,
credentials or raw exception text are required.

The original launch evidence, executable identity checks, OS controls,
response-to-frame binding and independent storage oracle require the
private receipts for full re-audit. The portable ledger verifies internal
consistency against their exported commitments. A digest alone does not
prove external provenance or that caches were cold.

## Reading the results

| File | Contents |
|---|---|
| `summary.json` | All scheduled slots and requests, issued and admitted counts, timeouts, blocked slots and failure classes |
| `work.csv` | Every diagnostic including refusals and selected strategy counters |
| `failures.csv` | Every failed or blocked slot, call statuses and its diagnostic outcome |
| `latency.csv` | Per-case and API arm summaries, preserving standalone timings |
| `blocks.csv` | Planned one-to-one arm comparisons, refusal reasons, order and individual ratios |
| `pairs.csv` | Matched-block ratios, quantiles and losses by API, case and period |
| `observations.json.gz` | Every portable observation needed to regenerate the tables |

A treatment must first pass an independent diagnostic for the same API
and page. A failed diagnostic blocks only that treatment's scheduled
timing slots. A request failure stops the worker. All remaining requests
stay unissued. A timing slot is credited only if every call, including
warmups, passes its oracle and agrees with the diagnostic's exact
sequence, columns and multiplicities. The admission rule can reject a
different legal ordering in the absence of ORDER BY.

A standalone timing stays visible if another arm fails. Each ratio
requires both workers to pass, the same API, page, block, declared cache
treatment, warmup and repetition counts, and exact matching column order,
bag and sequence. An ambiguous repeated treatment in one block receives
no ratio. Missing controls never supply a ratio, zero time or substitute
deadline. The arm appearing later in stock, off, on, rank, adaptive,
profile, suffix is the trial. Ratios divide trial by control. Values above
one are losses. Within-candidate comparisons isolate the flag. Stock
contrasts include other code differences.

- `all` pools measured calls. `first` is the physical first call when no
  explicit warmup is issued. `repeat` covers measured calls after the
  first in the same process. Priming requests stay in the ledger.
- Latency quantiles are nearest ranks over credited calls. Within each
  matched block, ratios use sums of measured durations. Pair percentiles
  are nearest ranks over block ratios. The total ratio divides the two
  sums across all matched blocks. Samples within a process are dependent.
- `api` is native engine time through ID or owned consumption, excluding
  JSON export, or HTTP time through response consumption over a fresh
  loopback connection. `wall` includes framing and transport. `exchange`
  adds client call bookkeeping. Each QPS is credited calls divided by
  the sum of corresponding durations.
- `window_qps` uses elapsed time from the first to the last selected
  call, including the inter-call gaps within each worker. `worker_qps`
  includes startup, warmups and teardown of credited workers.
  `elapsed_qps` also includes hooks and failed workers in that arm, with
  fully credited measured completions as the numerator. Neither counts
  blocked slots as executed. The two whole-worker rates and peak memory
  apply to the entire arm even on first or repeat rows.
- Durations are nanoseconds and sizes are bytes. Peak process RSS comes
  from wait4 where available. `all_rss_bytes` includes failed workers with
  counters. Linked scratch allocation is sampled every 50 ms. Unlinked
  writes or brief spikes can be missed. The internal query budget does
  not limit total process RSS.
- `page_rank_reads` counts accepted rank visits. `page_profile_hits` counts
  table answers after construction. `page_profile_points` counts point
  probes. `page_profile_total` is present only for a complete certificate.
  `page_suffix_weight` is present only for an accepted suffix. Profile
  and suffix counters are logical work. Diagnostic runs are traced and
  stay separate from untraced timings.
- `cache` is an operator declaration. The HTTP server performs a fixed
  readiness COUNT before page requests. A first call on a new process
  alone cannot establish a flushed OS cache.
