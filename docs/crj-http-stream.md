# Checking a large WDBench answer through a bounded HTTP stream

One local, opt-in HTTP validation reached the terminal frame and
matched all 709,993 typed rows of c2rpqs/143 to the
[independent HDT reference](../bench/results/crj-reference/independent-v1.json).
The [receipt](../bench/results/crj-http-stream/verified.json)
preserves the ordinary byte-limit crossing. This run uses its own
process, expanded limits and a separate ledger. It contributes no
completion or latency sample to the standard sweep.

| Observation | Value |
|---|---:|
| Triples in derived store | 1,253,567,798 |
| Ordinary answer limit in bytes | 33,554,432 |
| Decoded bytes before the first crossing frame | 33,479,078 |
| Complete decoded bytes | 149,585,107 |
| Additional decoded bytes including that frame | 116,106,029 |
| Compressed client scratch peak in bytes | 10,118,474 |
| Python process high-water RSS in bytes | 61,489,152 |
| Child process high-water RSS in bytes | 2,697,904,128 |
| CRJ traversal charge peak in bytes | 764,115,768 |

The [bounded-drain arm](crj-http-drain.md) allows 32 MiB of additional
payload. This response requires more than three times that allowance.
The validation reader therefore uses a different protocol with its
own byte, row, disk and time budgets. A byte crossing records what
the ordinary reader would reject on **this response**. It cannot
establish what another binary or a shorter timeout would have
returned. The earlier full-corpus main controls timed out on this
query in both interfaces.

## From capped frames to an independently checked typed bag

```mermaid
flowchart TD
    subgraph Before
      H[HTTP response] --> C[Ordinary bounded reader]
      C -->|Frame exceeds budget| A[Abort or bounded discard]
    end
    subgraph Separate_validation
      V[Dedicated one-shot worker] --> F[Strict frame iterator]
      F --> B[Record ordinary limit crossing]
      B --> J[Incremental SELECT parser]
      J --> S[Canonical typed rows and compressed runs]
      S --> M[Merge with duplicate counts]
      M --> T[Require terminal frame and compare HDT digest]
      F -->|Budget loss or error| X[Unverified]
      J -->|Invalid answer| X
      S -->|Scratch limit| X
    end
```

The [frame adapter](../bench/vldb/wdbench/http_stream_verify.py)
receives a frame's declared length before the parser admits its
payload. At the first crossing it records the accepted prefix and
returns exactly the remaining verification budget. The crossing
frame counts in full. A further overflow interrupts the connection.
The same absolute 182 s alarm covers upload, response, parsing, merge
and comparison. The server query limit is 180 s and startup has its
own 200 s deadline. Every outcome closes the connection and reaps the
dedicated process. Slow verification can apply backpressure to the
server. No time measurement from this protocol is used for ranking.

The client forwards blocks of up to 256 KiB through a 32 KiB read
interface to the [incremental SELECT parser](../bench/vldb/verify_select.py).
It validates the projection, term types, datatype or language tags
and unbound positions. Rows use the same canonical bytes as the
ordinary verifier. The [external merger](../bench/vldb/select_runs.py)
sorts bounded runs, combines equal adjacent rows and hashes each
duplicate with its original multiplicity. This handles arbitrary row,
variable and JSON member order. Member order may require an additional
temporary run. All compressed runs use the same 128 MiB scratch cap.
The final typed digest requires successful JSON parsing, full framing,
the exact count and equality with the independent reference. A
mismatch is retained as a failure. Malformed or truncated bodies,
unsupported terms, budget exhaustion and timeouts get no typed credit.

The response limits are 512 MiB and one million rows. The 181-byte
request fits the 16 MiB request cap. The parser bounds individual
records at 128 KiB and projections at 1,024 variables. It rejects
blank nodes and quoted triples. The sort targets 2 MiB batches and
merges up to four runs at once. Scratch accounting charges compressed
file lengths, including simultaneous input and output files during
merges. It excludes filesystem allocation granularity, server scratch
and cache effects. These algorithmic budgets do not impose a process
RSS ceiling. The process peaks use macOS resource accounting and
include the client and server's other work. The high-water marks need
not occur simultaneously. No Linux cgroup was involved.

The local worker is the same release binary as the
[supervision experiment](crj-http-recycle.md), built at b976e39c
with the server feature. This check opts in to meeting, two Rayon
threads, 1,024 MiB cache and 1,024 MiB query memory. The dispatch
meter recorded 15,207,731 input rows, 413,014 distinct pairs,
647,158 events, 402,522 edge visits and 323,579 rounds without a
fallback. The [prior expanded trace](../bench/results/crj-prefixes/expanded.jsonl)
agrees on the demand shape and work counts. The memory charge is
checked separately because tracing changes allocation.

## Reproduce

```sh
w=bench/vldb/wdbench
r=bench/results/crj-http-stream
python3 -B "$w/http_stream_audit.py" verify "$r/verified.json"
python3 -B -m unittest discover -s "$w" -p 'test_http_stream.py'
```

The offline checks bind the receipt to the reference, prior work
counters and limits. The test suite additionally exercises malformed
framing, a stalled body, late syntax errors, a count-preserving
duplicate substitution, changed projection, scratch exhaustion and a
multi-run external merge. Recomputing the typed digest itself needs
the response body. The public receipt omits that body, so a fresh
capture needs the original WDBench checkout, manifest-matched derived
store and local server executable.

```sh
nice -n 18 python3 -B "$w/http_stream_audit.py" capture "$source" "$store" "$binary" "$new_ledger"
python3 -B "$w/http_stream_audit.py" verify "$new_ledger"
```
